//! Local administrative import of approved native snapshot readback.

use std::collections::HashSet;
use std::fs::File;
use std::io::{self, Read};
use std::net::IpAddr;
use std::path::Path;

use memscope_protocol::evidence::{
    SnapshotArtifact, SnapshotBasis, SnapshotManifest, SnapshotReadback,
};
use memscope_protocol::observation::{Observation, ObservationEvent};
use sha2::{Digest, Sha256};
use sqlx::postgres::{PgConnectOptions, PgPoolOptions};

use crate::Error;
use crate::evidence::MAX_CAPTURED_CONTENT_BYTES;
use crate::evidence::content::digest_matches;
use crate::evidence::content::manifests::EventManifests;
use crate::journal::Receipt;
use crate::journal::ingest::append_observations;
use crate::journal::sources::valid_source_id;

/// Bound atomic inventory admission and the number of historical rows per check.
const MAX_INVENTORY_RECORDS: usize = 256;

/// Failure to verify or import a native snapshot.
#[derive(Debug, thiserror::Error)]
pub enum SnapshotError {
    /// An invalid or unsupported manifest.
    #[error("invalid snapshot manifest")]
    InvalidManifest,
    /// Snapshot import requires local database administration.
    #[error("snapshot import requires a local Journal database")]
    NonLocalDatabase,
    /// One of the supplied files could not be opened or read.
    #[error("snapshot artifact could not be read")]
    ArtifactIo(#[from] io::Error),
    /// An artifact differs from the approved manifest.
    #[error("snapshot artifact length or checksum mismatch")]
    ArtifactMismatch,
    /// The Journal rejected the observation or could not store it.
    #[error(transparent)]
    Journal(#[from] Error),
}

/// Check the manifest's syntax and field bounds before opening files or storage.
///
/// When present, the anchor names the latest observation at or before the cut.
/// Core verifies the anchor inside the append transaction.
fn valid_manifest(manifest: &SnapshotManifest) -> bool {
    let snapshot = &manifest.snapshot;
    let valid_uuid =
        |value: &str| uuid::Uuid::parse_str(value).is_ok_and(|parsed| parsed.to_string() == value);
    let text = |value: &str, max| !value.is_empty() && value.len() <= max && !value.contains('\0');
    manifest.schema_version == 1
        && valid_source_id(&manifest.source_id)
        && valid_uuid(&manifest.event_id)
        && valid_uuid(&snapshot.scope_lifecycle)
        && text(&snapshot.native_scope, 128)
        && (1..=32).contains(&snapshot.artifacts.len())
        && snapshot.captured_at.len() <= 35
        && snapshot.captured_at.parse::<jiff::Timestamp>().is_ok()
        && snapshot.through.len() <= 19
        && snapshot.through.parse::<i64>().is_ok_and(|position| {
            position >= 0
                && position.to_string() == snapshot.through
                && match &snapshot.through_event {
                    None => true,
                    Some(anchor) => {
                        position > 0
                            && valid_source_id(&anchor.source_id)
                            && valid_uuid(&anchor.event_id)
                    }
                }
        })
        && match &manifest.readback {
            SnapshotReadback::Record {
                native_id,
                text: body,
            } => text(native_id, 128) && text(body, MAX_CAPTURED_CONTENT_BYTES),
            SnapshotReadback::Inventory { records } => {
                let mut identities = HashSet::new();
                let mut events = HashSet::from([&manifest.event_id]);
                snapshot.through_event.is_some()
                    && records.len() <= MAX_INVENTORY_RECORDS
                    && records.iter().all(|record| {
                        valid_uuid(&record.event_id)
                            && events.insert(&record.event_id)
                            && identities.insert(&record.native_id)
                            && text(&record.native_id, 128)
                            && text(&record.text, MAX_CAPTURED_CONTENT_BYTES)
                    })
            }
        }
}

/// Check one local artifact's declared name, length, and content digest.
///
/// The manifest identifies a regular file directly in the approved directory.
/// Hash at most the declared length plus one byte to detect trailing data.
fn verify_artifact(directory: &Path, artifact: &SnapshotArtifact) -> Result<(), SnapshotError> {
    let expected = artifact.sha256.as_str();
    let name = artifact.name.as_str();
    let length = artifact
        .byte_length
        .parse::<u64>()
        .ok()
        .filter(|length| length.to_string() == artifact.byte_length)
        .ok_or(SnapshotError::InvalidManifest)?;
    if expected.len() != 64
        || !expected
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        || !(1..=128).contains(&name.len())
        || matches!(name, "." | "..")
        || !name
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.'))
    {
        return Err(SnapshotError::InvalidManifest);
    }
    let path = directory.join(name);
    let metadata = path.symlink_metadata()?;
    if !metadata.is_file() || metadata.len() != length {
        return Err(SnapshotError::ArtifactMismatch);
    }
    let limit = length
        .checked_add(1)
        .ok_or(SnapshotError::InvalidManifest)?;
    let mut file = File::open(path)?.take(limit);
    let mut hasher = Sha256::new();
    let mut buffer = [0; 8192];
    loop {
        let count = file.read(&mut buffer)?;
        if count == 0 {
            break;
        }
        hasher.update(&buffer[..count]);
    }
    if !digest_matches(&hasher.finalize(), expected) || file.limit() != 1 {
        return Err(SnapshotError::ArtifactMismatch);
    }
    Ok(())
}

/// Build one administrative observation that carries no producer grant.
fn observation(
    event_id: String,
    snapshot: SnapshotBasis,
    record: Option<(String, String)>,
    members: Option<Vec<String>>,
) -> Observation {
    let (native_id, text) = record.map_or((None, None), |(id, body)| (Some(id), Some(body)));
    Observation {
        event_id,
        producer_id: None,
        producer_epoch: None,
        sequence: None,
        session_id: None,
        run_id: None,
        operation_id: None,
        authentication: None,
        request_context: None,
        payload: ObservationEvent::StateObserved {
            native_id,
            text,
            snapshot,
            members,
        },
    }
}

/// Imports a verified readback from a quiescent snapshot through local database access.
///
/// The operator attests to the native readback and scope. This operation checks
/// the manifest's files, registered source, and boundary before appending.
/// Supply the initialized local Journal database URL and the administrator-approved
/// artifact directory. An inventory declares all records at the referenced
/// task entry. Its members and anchor commit together and the receipt names
/// the anchor. The native store and artifacts are only read by the operator.
///
/// # Errors
/// Rejects invalid manifests, remote database access, mismatched artifacts, and
/// conflicting or unavailable Journal evidence.
pub async fn import_snapshot(
    database_url: &str,
    manifest: SnapshotManifest,
    artifact_directory: &Path,
) -> Result<Receipt, SnapshotError> {
    if !valid_manifest(&manifest) {
        return Err(SnapshotError::InvalidManifest);
    }
    let options = database_url
        .parse::<PgConnectOptions>()
        .map_err(Error::from)?;
    if options.get_socket().is_none()
        && !options
            .get_host()
            .parse::<IpAddr>()
            .is_ok_and(|address| address.is_loopback())
    {
        return Err(SnapshotError::NonLocalDatabase);
    }
    let mut names = HashSet::new();
    for artifact in &manifest.snapshot.artifacts {
        if !names.insert(&artifact.name) {
            return Err(SnapshotError::InvalidManifest);
        }
        verify_artifact(artifact_directory, artifact)?;
    }

    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect_with(options)
        .await
        .map_err(Error::from)?;
    let events = match manifest.readback {
        SnapshotReadback::Record { native_id, text } => vec![observation(
            manifest.event_id,
            manifest.snapshot,
            Some((native_id, text)),
            None,
        )],
        SnapshotReadback::Inventory { records } => {
            let mut members = Vec::with_capacity(records.len());
            let mut events = Vec::with_capacity(records.len() + 1);
            for record in records {
                members.push(record.event_id.clone());
                events.push(observation(
                    record.event_id,
                    manifest.snapshot.clone(),
                    Some((record.native_id, record.text)),
                    None,
                ));
            }
            events.push(observation(
                manifest.event_id,
                manifest.snapshot,
                None,
                Some(members),
            ));
            events
        }
    };
    append_observations(
        &pool,
        &manifest.source_id,
        events,
        Vec::new(),
        &EventManifests::new(),
    )
    .await?
    .pop()
    .ok_or(SnapshotError::InvalidManifest)
}
