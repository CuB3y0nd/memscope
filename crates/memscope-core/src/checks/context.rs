//! Resolve independently selected memory evidence for one actual model invocation.

use memscope_protocol::{
    CapturedText, EventRef, MappingCoverage, Observation, ObservationEvent, RuleInputRef,
};
use sqlx::PgConnection;

use super::administration::RuleError;

/// Load exact mapped fragments only after all scope and delivery checks pass.
///
/// A deployment-qualified capture source declares the exact inserted text.
/// Core checks delivery, the selected invocation and actual recall origins.
pub(super) async fn memory_texts<'a>(
    tx: &mut PgConnection,
    subject: &EventRef,
    through: i64,
    observation: &'a Observation,
    input: Option<&RuleInputRef>,
) -> Result<Option<Vec<&'a str>>, RuleError> {
    let (
        ObservationEvent::ContextUse {
            request,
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
            JOIN journal_sources source ON source.source_id = model.source_id
                AND source.complete_context_mapping
            JOIN rule_inputs input ON input.source_id = model.source_id
                AND input.event_id = model.event_id AND input.input_id = $4 AND input.revision = $5
            JOIN rule_input_data data ON data.data_id = input.data_id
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
              AND ($6 OR EXISTS (
                  SELECT 1 FROM content_refs ref JOIN content_objects obj USING (content_id)
                  WHERE ref.source_id = model.source_id AND ref.event_id = model.event_id
                    AND ref.field = 'model_request' AND obj.source_complete AND obj.verified
              ))
              AND (
                  SELECT count(*) FROM verified_context_recalls origin
                  WHERE origin.source_id = model.source_id AND origin.context_event_id = model.event_id
                    AND origin.retrieval_position <= $3
              ) = $7
        )",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(through)
    .bind(&input.id)
    .bind(input.revision.parse::<i64>().map_err(|_| RuleError::Invalid)?)
    .bind(matches!(request, CapturedText::Available { text } if !text.is_empty()))
    .bind(i64::try_from(origin_count).map_err(|_| RuleError::Invalid)?)
    .fetch_one(tx)
    .await?;
    Ok(verified.then_some(texts))
}
