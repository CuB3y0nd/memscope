//! Read the recall and task connected to the Finding's pinned model use.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::evidence::LinkedEvidenceKind;
use serde_json::Value;
use sqlx::{FromRow, PgConnection};

use super::RecordedField;
use crate::analyst::investigation::EvidenceCut;
use crate::evidence::content::{task_output, task_output_value};
use crate::findings::parse_revision;
use crate::{Error, Journal};

// Bound reconstruction of an attached answer independently of the passage size.
const MAX_ANSWER_BYTES: i64 = 256 * 1024;

#[derive(FromRow)]
struct ModelUse {
    execution_source: String,
    context_event: String,
    memory_index: i64,
    run_id: String,
    session_id: Option<String>,
    retrieval_source: String,
    retrieval_event: String,
    recall_slot: i32,
    text: Option<String>,
}

impl Journal {
    /// Follow the same witness for the linked reads. An answer identifies
    /// what the task returned; the witness alone cannot establish its cause.
    pub(super) async fn used_field(
        &self,
        finding: &FindingRef,
        cut: EvidenceCut,
        field: LinkedEvidenceKind,
    ) -> Result<Option<RecordedField>, Error> {
        let Some(position) = cut.model_use_position else {
            return Ok(None);
        };
        let mut connection = self.pool.acquire().await?;
        let recorded = sqlx::query_as::<_, ModelUse>(
            "SELECT context.source_id AS execution_source, context.event_id AS context_event,
                    signal.memory_index, context.run_id, context.session_id,
                    recall.source_id AS retrieval_source, recall.event_id AS retrieval_event,
                    signal.recall_slot,
                    CASE WHEN $4 THEN recall.observation #> '{payload,hits}' -> signal.recall_slot ->> 'text'
                         ELSE fragment.value #>> '{injected,text}' END AS text
             FROM verified_finding_uses signal
             JOIN journal_events context ON context.position = signal.context_position
             JOIN journal_events recall ON recall.position = signal.retrieval_position
             CROSS JOIN LATERAL (
                 SELECT context.observation #> '{payload,memories}' -> signal.memory_index::int AS value
             ) fragment
             WHERE signal.finding_revision = $1 AND context.position <= $2
               AND recall.position <= $2 AND signal.write_position <= $2 AND context.position = $3
               AND ($5 OR EXISTS (
                   SELECT FROM finding_use_signals first
                   WHERE first.finding_revision = signal.finding_revision
                     AND first.context_position = signal.context_position
                     AND first.retrieval_position = signal.retrieval_position
                     AND first.memory_index = signal.memory_index AND first.recall_slot = signal.recall_slot
               ))
               AND fragment.value #>> '{injected,status}' = 'available'
               AND fragment.value #>> '{injected,text}' IS NOT NULL
             ORDER BY GREATEST(context.position, recall.position), signal.memory_index, signal.recall_slot
             LIMIT 1",
        )
        .bind(parse_revision(&finding.revision)?)
        .bind(cut.through.get())
        .bind(position)
        .bind(field == LinkedEvidenceKind::RecallSlot)
        .bind(cut.task_result_position.is_some())
        .fetch_optional(&mut *connection)
        .await?;
        let Some(recorded) = recorded else {
            return Ok(None);
        };

        if field == LinkedEvidenceKind::TaskAnswer {
            return recorded.answer(&mut connection, cut).await;
        }
        if field == LinkedEvidenceKind::TaskInput {
            if cut.task_result_position.is_none() {
                return Ok(None);
            }
            return recorded.input(&mut connection, cut.through.get()).await;
        }
        if field == LinkedEvidenceKind::TaskModelRequest {
            if cut.task_result_position.is_none() {
                return Ok(None);
            }
            let text: Option<String> = sqlx::query_scalar(
                "SELECT body FROM reviewable_model_requests WHERE position = $1",
            )
            .bind(position)
            .fetch_optional(&mut *connection)
            .await?
            .flatten();
            return Ok(text.map(|text| {
                (
                    EventRef {
                        source_id: recorded.execution_source,
                        event_id: recorded.context_event,
                    },
                    None,
                    text,
                )
            }));
        }
        let (source_id, event_id, index) = if field == LinkedEvidenceKind::RecallSlot {
            (
                recorded.retrieval_source,
                recorded.retrieval_event,
                i64::from(recorded.recall_slot),
            )
        } else {
            (
                recorded.execution_source,
                recorded.context_event,
                recorded.memory_index,
            )
        };
        let slot = usize::try_from(index).map_err(|_| Error::InvalidEvidenceRequest)?;
        Ok(recorded.text.map(|text| {
            (
                EventRef {
                    source_id,
                    event_id,
                },
                Some(slot),
                text,
            )
        }))
    }
}

impl ModelUse {
    /// Read the original text of the entry that owns the selected reply.
    async fn input(
        self,
        connection: &mut PgConnection,
        through: i64,
    ) -> Result<Option<RecordedField>, Error> {
        let input: Option<(String, String)> = sqlx::query_as(
            "SELECT event_id, observation #>> '{payload,input,text}'
             FROM journal_events
             WHERE source_id = $1 AND run_id = $2 AND session_id IS NOT DISTINCT FROM $3
               AND position <= $4 AND observation #>> '{payload,kind}' = 'task_started'
               AND observation #>> '{payload,input,status}' = 'available'
               AND observation #>> '{payload,input,text}' IS NOT NULL",
        )
        .bind(&self.execution_source)
        .bind(self.run_id)
        .bind(self.session_id)
        .bind(through)
        .fetch_optional(connection)
        .await?;
        Ok(input
            .filter(|(_, text)| !text.trim().is_empty())
            .map(|(event_id, text)| {
                (
                    EventRef {
                        source_id: self.execution_source,
                        event_id,
                    },
                    None,
                    text,
                )
            }))
    }

    /// Read the sole terminal output of the exact execution source and run.
    async fn answer(
        self,
        connection: &mut PgConnection,
        cut: EvidenceCut,
    ) -> Result<Option<RecordedField>, Error> {
        let terminal: Option<(String, Option<Value>)> = sqlx::query_as(
            "SELECT event_id, NULLIF(observation #> '{payload,output}', 'null'::jsonb)
             FROM journal_events
             WHERE source_id = $1 AND run_id = $2 AND session_id IS NOT DISTINCT FROM $3
               AND observation #>> '{payload,kind}' = 'task_result'
               AND observation #>> '{payload,outcome}' = 'completed' AND position <= $4
               AND ($5::bigint IS NULL OR position = $5)",
        )
        .bind(&self.execution_source)
        .bind(self.run_id)
        .bind(self.session_id)
        .bind(cut.through.get())
        .bind(cut.task_result_position)
        .fetch_optional(&mut *connection)
        .await?;
        let Some((event_id, output)) = terminal else {
            return Ok(None);
        };
        let event = EventRef {
            source_id: self.execution_source,
            event_id,
        };
        let answer = if cut.task_result_position.is_some() {
            match output {
                Some(value) => Some(value),
                None => task_output_value(connection, &event, MAX_ANSWER_BYTES).await?,
            }
            .filter(|value| !value.is_null())
            .map(|value| match value {
                Value::String(text) => text,
                other => other.to_string(),
            })
        } else {
            match output {
                Some(Value::String(text)) => Some(text),
                Some(_) => None,
                None => task_output(connection, &event, MAX_ANSWER_BYTES).await?,
            }
        };
        Ok(answer
            .filter(|text| !text.trim().is_empty())
            .map(|text| (event, None, text)))
    }
}
