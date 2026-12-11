//! Local administrative import of one approved native observation.

use std::fs::File;
use std::io::{self, Read};
use std::net::IpAddr;
use std::path::Path;

use memscope_protocol::{
    Observation, ObservationEvent, SnapshotArtifact, SnapshotBasis, SnapshotManifest,
};
use sha2::{Digest, Sha256};
use sqlx::PgConnection;
use sqlx::postgres::{PgConnectOptions, PgPoolOptions};

use crate::{
    Error, MAX_CAPTURED_CONTENT_BYTES, Receipt, append_observations, content::EventManifests,
    digest_matches, valid_source_id,
};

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
        && text(&manifest.native_id, 128)
        && text(&manifest.text, MAX_CAPTURED_CONTENT_BYTES)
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

/// Bind a snapshot's claimed boundary to an existing position and event.
///
/// Use the append transaction's locked position and require the importing
/// source to be a registered Backend Adapter.
pub(crate) async fn validate_boundary(
    connection: &mut PgConnection,
    source_id: &str,
    snapshot: &SnapshotBasis,
    position: i64,
) -> Result<(), Error> {
    let through = snapshot
        .through
        .parse::<i64>()
        .map_err(|_| Error::InvalidBatch)?;
    if through > position {
        return Err(Error::InvalidBatch);
    }
    let registered: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM journal_sources WHERE kind = 'backend' AND source_id = $1)",
    )
    .bind(source_id)
    .fetch_one(&mut *connection)
    .await?;
    if !registered {
        return Err(Error::InvalidSource);
    }
    let latest: Option<(String, String)> = sqlx::query_as(
        "SELECT source_id, event_id FROM journal_events
          WHERE position <= $1 ORDER BY position DESC LIMIT 1",
    )
    .bind(through)
    .fetch_optional(connection)
    .await?;
    if latest
        .as_ref()
        .map(|(source, event)| (source.as_str(), event.as_str()))
        != snapshot
            .through_event
            .as_ref()
            .map(|event| (event.source_id.as_str(), event.event_id.as_str()))
    {
        return Err(Error::InvalidBatch);
    }
    Ok(())
}

/// Imports a verified readback from a quiescent snapshot through local database access.
///
/// The operator attests to the native readback and scope. This operation checks
/// the manifest's files, registered source, and boundary before appending.
/// Supply the local Journal database URL and the administrator-approved artifact
/// directory. The receipt identifies the observation's committed position.
/// An identical retry reuses that position.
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
    let event = Observation {
        event_id: manifest.event_id,
        producer_id: None,
        producer_epoch: None,
        sequence: None,
        session_id: None,
        run_id: None,
        operation_id: None,
        authentication: None,
        payload: ObservationEvent::StateObserved {
            native_id: manifest.native_id,
            text: manifest.text,
            snapshot: manifest.snapshot,
        },
    };
    append_observations(
        &pool,
        &manifest.source_id,
        vec![event],
        Vec::new(),
        &EventManifests::new(),
    )
    .await?
    .pop()
    .ok_or(SnapshotError::InvalidManifest)
}
use std::collections::HashSet;
