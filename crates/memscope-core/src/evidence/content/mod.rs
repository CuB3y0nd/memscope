//! Immutable content owned by individual observation fields.

pub(crate) mod chunks;
pub(crate) mod manifests;

use memscope_protocol::evidence::{ContentField, EventRef};
use memscope_protocol::observation::{CapturedText, ObservationEvent, OperationInputs};
use memscope_protocol::observation::{OperationName, OperationStatus};
use serde::Serialize;
use serde_json::Value;
use sqlx::types::Json;
use sqlx::{PgConnection, PgExecutor};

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
    Ok(task_output_value(tx, subject, maximum_bytes)
        .await?
        .and_then(|value| match value {
            Value::String(text) => Some(text),
            _ => None,
        }))
}

/// Decode a verified attached JSON output for an already authorized result.
pub(crate) async fn task_output_value(
    tx: &mut PgConnection,
    subject: &EventRef,
    maximum_bytes: i64,
) -> Result<Option<Value>, sqlx::Error> {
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
