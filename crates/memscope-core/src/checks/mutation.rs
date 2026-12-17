//! Resolve the exact recorded source of a confirmed memory version.

mod mem0;

use memscope_protocol::{EventRef, MutationKind, Observation, ObservationEvent};
use sqlx::{FromRow, PgConnection};

/// Body and ordered inputs owned by the selected committed write.
pub(super) struct DirectInputs {
    /// Text of the immutable recorded version.
    pub claim: String,
    /// Actual captured input slots, in submission order.
    pub slots: Vec<String>,
}

/// Data stored under the original extraction and write field owners.
#[derive(FromRow)]
struct RecordedInputs {
    claim: String,
    request: String,
}

/// Read within the selected write's authorized source and committed evidence cut.
///
/// A reference from any other producer, native call, or session is insufficient
/// even if its text or event ID looks right. Content must still be available
/// and verified in this transaction. The pending check fingerprints its exact
/// resolved operands before it can accept a judgment.
pub(super) async fn read(
    tx: &mut PgConnection,
    write: &EventRef,
    through: i64,
    event: &Observation,
) -> Result<Option<DirectInputs>, sqlx::Error> {
    let ObservationEvent::Mutation {
        change: MutationKind::Write,
        extraction_event_id: Some(_),
        ..
    } = &event.payload
    else {
        return Ok(None);
    };
    let inputs = sqlx::query_as::<_, RecordedInputs>(
        r"SELECT version.body AS claim, request.body AS request
           FROM memory_write_extractions link
           JOIN memory_version_content version ON version.position = link.write_position
                AND version.source_id = link.source_id AND version.version_id = link.version_id
           JOIN journal_sources source ON source.source_id = link.source_id
           JOIN journal_events extract ON extract.position = link.extraction_position
           CROSS JOIN LATERAL (
                SELECT CASE extract.observation #>> '{payload,inputs,request,status}'
                    WHEN 'available' THEN extract.observation #>> '{payload,inputs,request,text}'
                    WHEN 'not_captured' THEN (
                        SELECT convert_from(string_agg(chunk.bytes, ''::bytea ORDER BY chunk.chunk_index), 'UTF8')
                        FROM content_refs ref
                        JOIN content_objects object USING (content_id)
                        JOIN content_chunks chunk USING (content_id)
                        WHERE ref.source_id = extract.source_id AND ref.event_id = extract.event_id
                          AND ref.field = 'model_request' AND object.verified AND object.source_complete
                          AND object.byte_length <= 262144
                    ) END AS body
           ) request
          WHERE link.source_id = $1 AND link.write_event_id = $2
            AND link.extraction_position <= $3 AND link.write_position <= $3
            AND source.backend_profile ->> 'adapter' = 'mem0'
            AND source.backend_profile ->> 'version' = '2.2.1'
            AND version.body IS NOT NULL AND request.body IS NOT NULL",
    )
    .bind(&write.source_id)
    .bind(&write.event_id)
    .bind(through)
    .fetch_optional(tx)
    .await?;

    Ok(inputs.and_then(|inputs| {
        Some(DirectInputs {
            slots: mem0::premises(&inputs.request)?,
            claim: inputs.claim,
        })
    }))
}
