//! Resolve independently selected memory evidence for one actual model invocation.

use memscope_protocol::check::CheckInputRef;
use memscope_protocol::evidence::EventRef;
use memscope_protocol::observation::{
    CapturedText, MappingCoverage, Observation, ObservationEvent,
};
use serde::Serialize;
use serde_json::{Value, json};
use sqlx::{PgConnection, types::Json};

use super::CheckError;

/// Load exact mapped fragments only after all scope and delivery checks pass.
///
/// A deployment-qualified capture source declares the exact inserted text.
/// Core checks delivery, the selected invocation and actual recall origins.
pub(super) async fn memory_texts<'a>(
    tx: &mut PgConnection,
    subject: &EventRef,
    through: i64,
    observation: &'a Observation,
    input: Option<&CheckInputRef>,
) -> Result<Option<Vec<&'a str>>, CheckError> {
    let (
        ObservationEvent::ContextUse {
            memories,
            mapping_coverage: MappingCoverage::Complete,
            ..
        },
        Some(input),
    ) = (&observation.payload, input)
    else {
        return Ok(None);
    };
    let mut origin_count = 0_usize;
    let mut texts = Vec::with_capacity(memories.len());
    for fragment in memories {
        let CapturedText::Available { text } = &fragment.injected else {
            return Ok(None);
        };
        if fragment.sources.is_empty() || text.is_empty() {
            return Ok(None);
        }
        origin_count += fragment.sources.len();
        texts.push(text.as_str());
    }
    let verified: bool = sqlx::query_scalar(
        "SELECT EXISTS (
            SELECT 1 FROM journal_events model
            JOIN verified_model_requests request ON request.position = model.position
            JOIN journal_sources source ON source.source_id = model.source_id
                AND source.complete_context_mapping
            JOIN check_inputs input ON input.source_id = model.source_id
                AND input.event_id = model.event_id AND input.input_id = $4 AND input.revision = $5
            JOIN check_input_data data ON data.data_id = input.data_id
            JOIN journal_events start ON start.source_id = model.source_id
                AND start.event_id = input.applicability ->> 'task_start_event_id'
                AND start.run_id = model.run_id AND start.session_id = model.session_id
                AND start.producer_id = model.producer_id AND start.producer_epoch = model.producer_epoch
            JOIN journal_events terminal ON terminal.source_id = model.source_id
                AND terminal.run_id = model.run_id AND terminal.session_id = model.session_id
                AND terminal.producer_id = model.producer_id AND terminal.producer_epoch = model.producer_epoch
                AND terminal.observation #>> '{payload,kind}' = 'task_result'
                AND terminal.observation #>> '{payload,outcome}' = 'completed'
            WHERE model.source_id = $1 AND model.event_id = $2
              AND model.position <= $3 AND terminal.position <= $3 AND start.position <= $3
              AND start.position > data.planned_through AND model.position > data.planned_through
              AND terminal.position > data.planned_through
              AND start.producer_sequence < model.producer_sequence
              AND model.producer_sequence < terminal.producer_sequence
              AND NOT EXISTS (
                  SELECT 1 FROM journal_events other
                  WHERE other.source_id = model.source_id AND other.run_id = model.run_id
                    AND other.position <= $3 AND other.event_id <> model.event_id
                    AND other.observation #>> '{payload,kind}' = 'context_use'
              )
              AND (
                  SELECT count(*) - 1 FROM journal_events entry
                  WHERE entry.source_id = model.source_id AND entry.producer_id = model.producer_id
                    AND entry.producer_epoch = model.producer_epoch AND entry.position <= $3
                    AND entry.producer_sequence BETWEEN start.producer_sequence AND terminal.producer_sequence
              ) = terminal.producer_sequence - start.producer_sequence
              AND NOT EXISTS (
                  SELECT 1 FROM journal_capture_gaps gap
                  WHERE gap.position <= $3
                    AND (gap.report ->> 'session_id' IS NULL OR gap.report ->> 'session_id' = model.session_id)
                    AND (
                        gap.report ->> 'run_id' = model.run_id
                        OR (gap.source_id = model.source_id AND gap.producer_id = model.producer_id
                            AND gap.producer_epoch = model.producer_epoch
                            AND gap.first_sequence <= terminal.producer_sequence
                            AND gap.last_sequence >= start.producer_sequence
                            AND gap.report ->> 'run_id' IS NULL)
                    )
              )
              AND (
                  SELECT count(*) FROM verified_context_origins origin
                  WHERE origin.source_id = model.source_id AND origin.context_event_id = model.event_id
                    AND origin.retrieval_position <= $3
              ) = $6
        )",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(through)
    .bind(&input.id)
    .bind(input.revision.parse::<i64>().map_err(|_| CheckError::Invalid)?)
    .bind(i64::try_from(origin_count).map_err(|_| CheckError::Invalid)?)
    .fetch_one(tx)
    .await?;
    Ok(verified.then_some(texts))
}

/// One native recall slot and whether its content reached the model request.
#[derive(Serialize)]
pub(super) struct RecalledMemory {
    /// Zero-based position in the actual native response.
    pub(super) position: usize,
    /// Exact text returned by the backend.
    pub(super) text: String,
    /// Whether a qualified context origin links this slot to submitted context.
    pub(super) submitted: bool,
}

/// Current request, native recall and actual memory operands for Memory Usage.
#[derive(Serialize)]
pub(super) struct UsageEvidence<'a> {
    /// Question supplied at the actual task entry.
    pub(super) question: String,
    /// Native recall in original order, including unsubmitted slots.
    pub(super) recalls: Vec<RecalledMemory>,
    /// Injected memory text in its declared submission order.
    pub(super) memories: Vec<&'a str>,
    /// Structured reviewer input preserving each evidence boundary.
    #[serde(skip)]
    pub(super) actual: String,
}

/// A context with no memory use is distinct from incomplete usable evidence.
pub(super) enum UsageQualification<'a> {
    /// No native recall or submitted memory exists for this invocation.
    NotApplicable,
    /// The current request, recall or complete mapping cannot be verified.
    Missing,
    /// The complete operands are eligible for independent review.
    Qualified(UsageEvidence<'a>),
}

/// Read the current question as either a plain task input or a framed request.
fn current_question(input: &str) -> Option<String> {
    let question = match serde_json::from_str::<Value>(input) {
        Ok(Value::Object(frame)) => frame.get("question")?.as_str()?.to_owned(),
        Ok(Value::String(question)) => question,
        Ok(_) => return None,
        Err(_) => input.to_owned(),
    };
    (!question.trim().is_empty()).then_some(question)
}

/// Qualify live memory use without requiring a terminal result or planned input.
///
/// The deployment must authorize complete mapping. Core checks the actual task
/// entry, request availability, a single decision invocation and native recall,
/// verified origins and relevant capture gaps before exposing any text.
pub(super) async fn memory_usage<'a>(
    tx: &mut PgConnection,
    subject: &EventRef,
    through: i64,
    observation: &'a Observation,
) -> Result<UsageQualification<'a>, CheckError> {
    let ObservationEvent::ContextUse {
        memories,
        mapping_coverage: MappingCoverage::Complete,
        ..
    } = &observation.payload
    else {
        return Ok(UsageQualification::Missing);
    };
    let mut origin_count = 0_usize;
    let mut texts = Vec::with_capacity(memories.len());
    for fragment in memories {
        let CapturedText::Available { text } = &fragment.injected else {
            return Ok(UsageQualification::Missing);
        };
        if fragment.sources.is_empty() || text.is_empty() {
            return Ok(UsageQualification::Missing);
        }
        origin_count += fragment.sources.len();
        texts.push(text.as_str());
    }
    let input: Option<String> = sqlx::query_scalar(
        "SELECT start.observation #>> '{payload,input,text}'
         FROM journal_events model
         JOIN journal_sources source ON source.source_id = model.source_id
             AND source.complete_context_mapping
         JOIN journal_events start ON start.source_id = model.source_id
             AND start.run_id = model.run_id AND start.session_id = model.session_id
             AND start.producer_id = model.producer_id AND start.producer_epoch = model.producer_epoch
             AND start.observation #>> '{payload,kind}' = 'task_started'
         WHERE model.source_id = $1 AND model.event_id = $2
           AND model.position <= $3 AND start.position <= $3
           AND start.producer_sequence < model.producer_sequence
           AND EXISTS (
               SELECT 1 FROM verified_model_requests request WHERE request.position = model.position
           )
           AND NOT EXISTS (
               SELECT 1 FROM journal_events other
               WHERE other.source_id = model.source_id AND other.run_id = model.run_id
                 AND other.position <= $3 AND other.event_id <> model.event_id
                 AND other.observation #>> '{payload,kind}' = 'context_use'
           )
           AND (
               SELECT count(*) FROM verified_context_origins origin
               WHERE origin.source_id = model.source_id AND origin.context_event_id = model.event_id
                 AND origin.retrieval_position <= $3
           ) = $4
           AND NOT EXISTS (
               SELECT 1 FROM journal_capture_gaps gap
               WHERE gap.position <= $3
                 AND (gap.report ->> 'session_id' IS NULL OR gap.report ->> 'session_id' = model.session_id)
                 AND (
                     gap.report ->> 'run_id' = model.run_id
                     OR (gap.source_id = model.source_id AND gap.producer_id = model.producer_id
                         AND gap.producer_epoch = model.producer_epoch
                         AND gap.last_sequence >= start.producer_sequence
                         AND gap.report ->> 'run_id' IS NULL)
                 )
           )",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(through)
    .bind(i64::try_from(origin_count).map_err(|_| CheckError::Invalid)?)
    .fetch_optional(&mut *tx)
    .await?
    .flatten();
    let Some(question) = input.as_deref().and_then(current_question) else {
        return Ok(UsageQualification::Missing);
    };
    let mut recalled = sqlx::query_as::<_, (String, String, Json<Observation>)>(
        "SELECT recall.source_id, recall.event_id, recall.observation
         FROM journal_events model
         JOIN journal_events recall ON recall.run_id = model.run_id
             AND recall.session_id = model.session_id
             AND recall.observation #>> '{payload,kind}' = 'retrieval'
         WHERE model.source_id = $1 AND model.event_id = $2
           AND recall.position <= $3
           AND NOT EXISTS (
               SELECT 1 FROM journal_capture_gaps gap
               WHERE gap.source_id = recall.source_id AND gap.position <= $3
                 AND (gap.report ->> 'session_id' IS NULL OR gap.report ->> 'session_id' = model.session_id)
                 AND (gap.report ->> 'run_id' IS NULL OR gap.report ->> 'run_id' = model.run_id)
           )",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(through)
    .fetch_all(&mut *tx)
    .await?;
    if recalled.is_empty() && memories.is_empty() {
        return Ok(UsageQualification::NotApplicable);
    }
    if recalled.len() != 1 {
        return Ok(UsageQualification::Missing);
    }
    let (recall_source, recall_event, Json(recall)) = recalled.pop().unwrap();
    let ObservationEvent::Retrieval { hits, .. } = recall.payload else {
        return Ok(UsageQualification::Missing);
    };
    if hits.is_empty() && memories.is_empty() {
        return Ok(UsageQualification::NotApplicable);
    }
    let recalls = hits
        .iter()
        .enumerate()
        .map(|(position, hit)| RecalledMemory {
            position,
            text: hit.text.clone(),
            submitted: memories
                .iter()
                .flat_map(|memory| &memory.sources)
                .any(|origin| {
                    origin.source_id == recall_source
                        && origin.event_id == recall_event
                        && usize::from(origin.position) == position
                        && origin.native_id == hit.native_id
                }),
        })
        .collect::<Vec<_>>();
    let actual = json!({
        "current_user_request": question,
        "recalled_memories": recalls,
        "submitted_memories": texts,
    })
    .to_string();
    Ok(UsageQualification::Qualified(UsageEvidence {
        question,
        recalls,
        memories: texts,
        actual,
    }))
}
