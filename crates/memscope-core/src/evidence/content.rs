//! Immutable content owned by individual observation fields.

use std::collections::HashMap;

use memscope_protocol::evidence::EventRef;
use memscope_protocol::evidence::{ContentField, ContentManifest, ContentPart, ContentRecord};
use memscope_protocol::observation::{
    CapturedText, Observation, ObservationEvent, OperationStatus,
};
use memscope_protocol::observation::{OperationInputs, OperationName};
use serde::Serialize;
use sha2::{Digest, Sha256};
use sqlx::types::Json;
use sqlx::{PgConnection, PgExecutor, PgPool};

use super::valid_event_id;
use crate::{Error, Journal};

/// The maximum size of an individual UTF-8 content chunk.
const CHUNK_BYTES: i64 = 8192;

/// Verified availability of the original content at the queried boundary.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ContentStatus {
    /// All declared bytes verified and the source captured the complete field.
    Available,
    /// The source captured a prefix, or declared bytes have yet to be verified.
    Partial,
}

/// Availability and size of the content owned by an observation field.
#[derive(Debug, Serialize)]
pub struct ContentSummary {
    /// Field to use when reading content through this event.
    pub field: ContentField,
    /// Current completeness of the captured field.
    pub status: ContentStatus,
    /// Declared byte length of the captured content as a decimal string.
    pub byte_length: String,
    /// Number of chunks declared at the observation boundary.
    pub chunks: u32,
    /// Number of chunks durably received.
    pub received: u32,
}

/// One authorized part of the bytes captured for an observation field.
#[derive(Debug, Serialize)]
pub struct ContentChunk {
    /// Zero-based position in the captured bytes.
    pub index: u32,
    /// Exact UTF-8 text received for this index.
    pub text: String,
}

/// Resolve the complete attached output for an already authorized task result.
/// The SDK stores a JSON value. Only a string can supply a plain-text answer.
pub(crate) async fn task_output(
    tx: &mut PgConnection,
    subject: &EventRef,
    maximum_bytes: i64,
) -> Result<Option<String>, sqlx::Error> {
    let bytes: Option<Vec<u8>> = sqlx::query_scalar(
        "SELECT body.bytes
         FROM content_refs reference
         JOIN content_objects object USING (content_id)
         JOIN LATERAL (
             SELECT string_agg(chunk.bytes, ''::bytea ORDER BY chunk.chunk_index) AS bytes
             FROM content_chunks chunk WHERE chunk.content_id = object.content_id
         ) body ON octet_length(body.bytes) = object.byte_length
            AND encode(sha256(body.bytes), 'hex') = object.sha256
         WHERE reference.source_id = $1 AND reference.event_id = $2
           AND reference.field = 'task_output' AND object.verified AND object.source_complete
           AND object.byte_length <= $3",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(maximum_bytes)
    .fetch_optional(tx)
    .await?;
    Ok(bytes.and_then(|bytes| serde_json::from_slice(&bytes).ok()))
}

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
pub(crate) fn validate_manifests(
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

/// Resolve extraction fields from the operation that owns them.
///
/// Input slots exist even when an operation fails. The response slot belongs
/// to a returned operation. Both manifest admission and reads use these slots.
fn extraction_fields(
    payload: &ObservationEvent,
) -> impl Iterator<Item = (ContentField, &CapturedText)> {
    let fields = match payload {
        ObservationEvent::Operation {
            name: OperationName::Extract,
            status,
            inputs: OperationInputs::Extraction(inputs),
            output,
        } => Some([
            (
                ContentField::ExtractionNewMessages,
                Some(&inputs.new_messages),
            ),
            (
                ContentField::ExtractionRecentMessages,
                Some(&inputs.recent_messages),
            ),
            (
                ContentField::ExtractionExistingMemories,
                Some(&inputs.existing_memories),
            ),
            (ContentField::ModelRequest, inputs.request.as_ref()),
            (
                ContentField::ExtractionResponse,
                matches!(status, OperationStatus::Returned).then_some(output),
            ),
        ]),
        _ => None,
    };
    fields
        .into_iter()
        .flatten()
        .filter_map(|(field, text)| text.map(|text| (field, text)))
}

/// Write manifests for a newly inserted event within its observation transaction.
pub(crate) async fn insert_manifests(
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
pub(crate) async fn verify_manifest_retry(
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

/// Store content-only uploads without acquiring the observation cursor lock.
pub(crate) async fn append_chunks(
    pool: &PgPool,
    source: &str,
    records: Vec<ContentRecord>,
) -> Result<(), Error> {
    let mut chunks: Vec<_> = records
        .into_iter()
        .map(|record| match record {
            ContentRecord::Chunk(chunk)
                if valid_event_id(&chunk.event_id)
                    && !chunk.text.is_empty()
                    && i64::try_from(chunk.text.len()).is_ok_and(|len| len <= CHUNK_BYTES) =>
            {
                Ok(chunk)
            }
            _ => Err(Error::InvalidBatch),
        })
        .collect::<Result<_, _>>()?;
    // Use the same object lock order in each transaction.
    chunks.sort_unstable_by(|left, right| {
        (&left.event_id, left.field).cmp(&(&right.event_id, right.field))
    });
    let mut transaction = pool.begin().await?;
    for chunk in &chunks {
        insert_chunk(&mut transaction, source, chunk).await?;
    }
    transaction.commit().await?;
    Ok(())
}

/// Lock one manifest, then count only new chunks and verify the last submission.
async fn insert_chunk(
    connection: &mut PgConnection,
    source: &str,
    chunk: &ContentPart,
) -> Result<(), Error> {
    let (content_id, expected_bytes, expected_chunks, digest, received_bytes, received_chunks): (
        i64, i64, i64, String, i64, i64,
    ) = sqlx::query_as(
        "SELECT o.content_id, o.byte_length, o.chunk_count, o.sha256, o.received_bytes, o.received_chunks
           FROM content_refs r JOIN content_objects o USING (content_id)
          WHERE r.source_id = $1 AND r.event_id = $2 AND r.field = $3
          FOR UPDATE OF o",
    )
    .bind(source)
    .bind(&chunk.event_id)
    .bind(chunk.field.as_str())
    .fetch_optional(&mut *connection)
    .await?
    .ok_or(Error::NotFound)?;

    let index = i64::from(chunk.index);
    if index >= expected_chunks {
        return Err(Error::InvalidBatch);
    }
    let text = chunk.text.as_bytes();
    let inserted = sqlx::query(
        "INSERT INTO content_chunks (content_id, chunk_index, bytes) VALUES ($1, $2, $3)
         ON CONFLICT DO NOTHING",
    )
    .bind(content_id)
    .bind(index)
    .bind(text)
    .execute(&mut *connection)
    .await?
    .rows_affected()
        != 0;
    if !inserted {
        let identical: bool = sqlx::query_scalar(
            "SELECT bytes = $3 FROM content_chunks WHERE content_id = $1 AND chunk_index = $2",
        )
        .bind(content_id)
        .bind(index)
        .bind(text)
        .fetch_one(connection)
        .await?;
        return if identical {
            Ok(())
        } else {
            Err(Error::Conflict)
        };
    }

    let bytes = received_bytes + i64::try_from(text.len()).map_err(|_| Error::InvalidBatch)?;
    let chunks = received_chunks + 1;
    let remaining = expected_chunks - chunks;
    if !(remaining..=remaining * CHUNK_BYTES).contains(&(expected_bytes - bytes)) {
        return Err(Error::InvalidBatch);
    }
    if remaining == 0 {
        verify_digest(connection, content_id, expected_chunks, &digest).await?;
    }
    sqlx::query(
        "UPDATE content_objects SET received_bytes = $2, received_chunks = $3, verified = $4
          WHERE content_id = $1",
    )
    .bind(content_id)
    .bind(bytes)
    .bind(chunks)
    .bind(remaining == 0)
    .execute(connection)
    .await?;
    Ok(())
}

/// Verify the assembled content without materializing its entire body in memory.
async fn verify_digest(
    connection: &mut PgConnection,
    content_id: i64,
    expected_chunks: i64,
    expected_digest: &str,
) -> Result<(), Error> {
    let mut digest = Sha256::new();
    let mut index = 0;
    while index < expected_chunks {
        let page: Vec<(i64, Vec<u8>)> = sqlx::query_as(
            "SELECT chunk_index, bytes FROM content_chunks
             WHERE content_id = $1 AND chunk_index >= $2 ORDER BY chunk_index LIMIT 32",
        )
        .bind(content_id)
        .bind(index)
        .fetch_all(&mut *connection)
        .await?;
        if page.is_empty() {
            return Err(Error::Conflict);
        }
        for (chunk_index, bytes) in page {
            if index != chunk_index {
                return Err(Error::Conflict);
            }
            digest.update(bytes);
            index += 1;
        }
    }
    if !digest_matches(&digest.finalize(), expected_digest) {
        return Err(Error::Conflict);
    }
    Ok(())
}

/// Read availability without reading body chunks for an already authorized owner.
pub(crate) async fn content_summaries<'e, E: PgExecutor<'e>>(
    executor: E,
    source: &str,
    event: &str,
) -> Result<Vec<ContentSummary>, Error> {
    let rows: Vec<(Json<ContentField>, bool, i64, i64, i64)> = sqlx::query_as(
        "SELECT to_jsonb(r.field), (o.verified AND o.source_complete),
                o.byte_length, o.chunk_count, o.received_chunks
           FROM content_refs r JOIN content_objects o USING (content_id)
          WHERE r.source_id = $1 AND r.event_id = $2 AND r.field <> 'memory_body' ORDER BY r.field",
    )
    .bind(source)
    .bind(event)
    .fetch_all(executor)
    .await?;
    rows.into_iter()
        .map(|(field, complete, bytes, chunks, received)| {
            Ok(ContentSummary {
                field: field.0,
                status: if complete {
                    ContentStatus::Available
                } else {
                    ContentStatus::Partial
                },
                byte_length: bytes.to_string(),
                chunks: u32::try_from(chunks).map_err(decode_error)?,
                received: u32::try_from(received).map_err(decode_error)?,
            })
        })
        .collect()
}

/// Describe inline extraction fields using the same boundaries as attached content.
///
/// A captured empty field still has a readable slot. A captured prefix remains
/// partial, and a field without inline text has no inline summary.
pub(super) fn inline_extraction_summaries(payload: &ObservationEvent) -> Vec<ContentSummary> {
    extraction_fields(payload)
        .filter_map(|(field, captured)| {
            Some(ContentSummary {
                field,
                status: if matches!(captured, CapturedText::Available { .. }) {
                    ContentStatus::Available
                } else {
                    ContentStatus::Partial
                },
                byte_length: captured.text()?.len().to_string(),
                chunks: 1,
                received: 1,
            })
        })
        .collect()
}

/// Report invalid stored content as a generic storage failure.
fn decode_error(error: impl std::error::Error + Send + Sync + 'static) -> sqlx::Error {
    sqlx::Error::Decode(Box::new(error))
}

impl Journal {
    /// Reads a single captured chunk through its source-local event and field.
    ///
    /// The caller may read received bytes of partial content. Its summary
    /// distinguishes those bytes from a complete captured field. A bounded
    /// inline model or extraction field is available as chunk zero.
    ///
    /// # Errors
    /// Rejects unauthorized credentials. Unknown ownership or missing content
    /// returns not found. Invalid stored data and access failures return storage errors.
    pub async fn content_chunk(
        &self,
        token: &str,
        source: &str,
        event: &str,
        field: ContentField,
        index: u32,
    ) -> Result<ContentChunk, Error> {
        self.authorize_read(token)?;
        let body: Option<Vec<u8>> = sqlx::query_scalar(
            "SELECT c.bytes FROM content_refs r JOIN content_chunks c USING (content_id)
              WHERE r.source_id = $1 AND r.event_id = $2 AND r.field = $3 AND c.chunk_index = $4",
        )
        .bind(source)
        .bind(event)
        .bind(field.as_str())
        .bind(i64::from(index))
        .fetch_optional(&self.pool)
        .await?;
        let text = match (body, index) {
            (Some(body), _) => String::from_utf8(body).map_err(decode_error)?,
            (None, 0) => self.inline_chunk(source, event, field).await?,
            (None, _) => return Err(Error::NotFound),
        };
        Ok(ContentChunk { index, text })
    }

    /// Read a bounded inline field after checking the owning event's exact type.
    async fn inline_chunk(
        &self,
        source: &str,
        event: &str,
        field: ContentField,
    ) -> Result<String, Error> {
        let member = match field {
            ContentField::ModelRequest => "request",
            ContentField::ModelResponse => "response",
            ContentField::TaskOutput | ContentField::ToolOutput => return Err(Error::NotFound),
            _ => {
                let Json(payload): Json<ObservationEvent> = sqlx::query_scalar(
                    "SELECT observation -> 'payload' FROM journal_events
                     WHERE source_id = $1 AND event_id = $2
                       AND observation #>> '{payload,kind}' = 'operation'
                       AND observation #>> '{payload,name}' = 'extract'",
                )
                .bind(source)
                .bind(event)
                .fetch_optional(&self.pool)
                .await?
                .ok_or(Error::NotFound)?;
                return extraction_fields(&payload)
                    .find(|(owner, _)| *owner == field)
                    .and_then(|(_, captured)| captured.text().map(str::to_owned))
                    .ok_or(Error::NotFound);
            }
        };
        sqlx::query_scalar::<_, Option<String>>(
            "SELECT CASE WHEN observation #>> '{payload,kind}' = 'context_use'
                         THEN observation #>> ARRAY['payload', $3, 'text']
                         ELSE observation #>> '{payload,inputs,request,text}' END
             FROM journal_events WHERE source_id = $1 AND event_id = $2
               AND (observation #>> '{payload,kind}' = 'context_use'
                    OR ($3 = 'request' AND observation #>> '{payload,kind}' = 'operation'
                        AND observation #>> '{payload,name}' = 'extract'))",
        )
        .bind(source)
        .bind(event)
        .bind(member)
        .fetch_optional(&self.pool)
        .await?
        .flatten()
        .ok_or(Error::NotFound)
    }
}

/// Compare a computed digest with its lowercase hexadecimal representation.
pub(crate) fn digest_matches(digest: &[u8], expected: &str) -> bool {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    digest
        .iter()
        .flat_map(|byte| [HEX[usize::from(byte >> 4)], HEX[usize::from(byte & 0xf)]])
        .eq(expected.bytes())
}
