//! Bind each immutable content manifest to a field of its owning event.
//!
//! Validation precedes ingest. The row is written in the event transaction,
//! and an idempotent retry must declare exactly the same field owners.

use std::collections::HashMap;

use memscope_protocol::evidence::{ContentField, ContentManifest, ContentRecord};
use memscope_protocol::observation::{CapturedText, Observation, ObservationEvent};
use memscope_protocol::observation::{OperationName, OperationStatus};
use sqlx::PgConnection;

use super::{CHUNK_BYTES, extraction_fields};
use crate::Error;

/// Validated manifest grouped by its source-local owner within the ingest batch.
pub(crate) type EventManifests = HashMap<String, Vec<Manifest>>;

/// Validated manifest fields in their persisted representations.
pub(crate) struct Manifest {
    /// Actual owner field within the observation payload.
    field: ContentField,
    /// Bytes declared by the capturing source.
    bytes: i64,
    /// Number of captured chunks expected from that source.
    chunks: i64,
    /// SHA-256 digest of the captured bytes.
    digest: String,
    /// Whether the capture includes all bytes of the source field.
    complete: bool,
}

/// Validate ownership, placeholders, and metadata before entering the append transaction.
pub(crate) fn validate(
    events: &[Observation],
    records: Vec<ContentRecord>,
) -> Result<EventManifests, Error> {
    let mut manifests = EventManifests::new();
    if records.is_empty() {
        return Ok(manifests);
    }
    let owners: HashMap<_, _> = events
        .iter()
        .map(|event| (event.event_id.as_str(), &event.payload))
        .collect();
    for record in records {
        let ContentRecord::Manifest(manifest) = record else {
            return Err(Error::InvalidBatch);
        };
        let (owner, manifest) = validate_manifest(manifest)?;
        let payload = owners.get(owner.as_str()).ok_or(Error::InvalidBatch)?;
        if !matches_slot(manifest.field, payload) {
            return Err(Error::InvalidBatch);
        }
        let entry = manifests.entry(owner).or_default();
        if entry.iter().any(|entry| entry.field == manifest.field) {
            return Err(Error::InvalidBatch);
        }
        entry.push(manifest);
    }
    Ok(manifests)
}

/// Parse exact byte length and digest and reject impossible declarations.
fn validate_manifest(manifest: ContentManifest) -> Result<(String, Manifest), Error> {
    let bytes: i64 = manifest
        .byte_length
        .parse()
        .map_err(|_| Error::InvalidBatch)?;
    let chunks = i64::from(manifest.chunks);
    if bytes.to_string() != manifest.byte_length
        || chunks == 0
        || !(chunks..=chunks * CHUNK_BYTES).contains(&bytes)
        || manifest.sha256.len() != 64
        || !manifest
            .sha256
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    {
        return Err(Error::InvalidBatch);
    }
    Ok((
        manifest.event_id,
        Manifest {
            field: manifest.field,
            bytes,
            chunks,
            digest: manifest.sha256,
            complete: manifest.complete,
        },
    ))
}

/// Check that the owner exposes the corresponding field as an empty inline slot.
fn matches_slot(field: ContentField, payload: &ObservationEvent) -> bool {
    match (field, payload) {
        (ContentField::TaskOutput, ObservationEvent::TaskResult { output: None, .. })
        | (
            ContentField::ToolOutput,
            ObservationEvent::Operation {
                name: OperationName::Tool,
                status: OperationStatus::Returned,
                output: CapturedText::NotCaptured,
                ..
            },
        )
        | (
            ContentField::ModelRequest,
            ObservationEvent::ContextUse {
                request: CapturedText::NotCaptured,
                ..
            },
        )
        | (
            ContentField::ModelResponse,
            ObservationEvent::ContextUse {
                response: CapturedText::NotCaptured,
                ..
            },
        ) => true,
        _ => extraction_fields(payload).any(|(owner, captured)| {
            owner == field && matches!(captured, CapturedText::NotCaptured)
        }),
    }
}

/// Write manifests for a newly inserted event within its observation transaction.
pub(crate) async fn insert(
    connection: &mut PgConnection,
    source: &str,
    event: &str,
    manifests: &[Manifest],
) -> Result<(), Error> {
    for manifest in manifests {
        sqlx::query(
            "WITH object AS (
                INSERT INTO content_objects (byte_length, chunk_count, sha256, source_complete)
                VALUES ($4, $5, $6, $7) RETURNING content_id
            ) INSERT INTO content_refs (source_id, event_id, field, content_id)
              SELECT $1, $2, $3, content_id FROM object",
        )
        .bind(source)
        .bind(event)
        .bind(manifest.field.as_str())
        .bind(manifest.bytes)
        .bind(manifest.chunks)
        .bind(&manifest.digest)
        .bind(manifest.complete)
        .execute(&mut *connection)
        .await?;
    }
    Ok(())
}

/// Require an event retry to declare the same immutable content ownership.
pub(crate) async fn verify_retry(
    connection: &mut PgConnection,
    source: &str,
    event: &str,
    manifests: &[Manifest],
) -> Result<(), Error> {
    let stored: Vec<(String, i64, i64, String, bool)> = sqlx::query_as(
        "SELECT r.field, o.byte_length, o.chunk_count, o.sha256, o.source_complete
           FROM content_refs r JOIN content_objects o USING (content_id)
          WHERE r.source_id = $1 AND r.event_id = $2 AND r.field <> 'memory_body'",
    )
    .bind(source)
    .bind(event)
    .fetch_all(connection)
    .await?;
    if stored.len() != manifests.len()
        || manifests.iter().any(|manifest| {
            !stored
                .iter()
                .any(|(field, bytes, chunks, digest, complete)| {
                    field == manifest.field.as_str()
                        && *bytes == manifest.bytes
                        && *chunks == manifest.chunks
                        && digest == &manifest.digest
                        && *complete == manifest.complete
                })
        })
    {
        return Err(Error::Conflict);
    }
    Ok(())
}
