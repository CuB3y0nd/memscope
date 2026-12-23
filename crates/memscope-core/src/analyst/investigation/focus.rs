//! Admit a completed reply only when the exact reviewed version reached its model.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::investigation::InvestigationTask;
use sqlx::FromRow;

use crate::{Error, Journal};

const MAX_TASK_CHOICES: i64 = 8;

#[derive(FromRow)]
pub(super) struct TaskChoice {
    pub(super) result_position: i64,
    pub(super) context_position: i64,
    result_source: String,
    result_event: String,
    input: Option<String>,
}

impl From<TaskChoice> for InvestigationTask {
    fn from(task: TaskChoice) -> Self {
        Self {
            result: EventRef {
                source_id: task.result_source,
                event_id: task.result_event,
            },
            input: task.input,
        }
    }
}

impl Journal {
    /// Resolve a single recorded reply or the most recent qualified choices.
    ///
    /// The task identity is scoped by its execution source, run and session.
    /// Only complete model evidence of the reviewed version qualifies, and the
    /// submitted fragment must precede the reply in the observed sequence.
    pub(super) async fn investigation_tasks(
        &self,
        revision: i64,
        through: i64,
        selected: Option<&EventRef>,
        pinned_position: Option<i64>,
    ) -> Result<Vec<TaskChoice>, Error> {
        Ok(sqlx::query_as(
            "SELECT DISTINCT ON (result.position)
                    result.position AS result_position, context.position AS context_position,
                    result.source_id AS result_source, result.event_id AS result_event,
                    CASE WHEN start.observation #>> '{payload,input,status}' = 'available'
                         THEN left(start.observation #>> '{payload,input,text}', 1024)
                    END AS input
             FROM verified_finding_uses witness
             JOIN journal_events context ON context.position = witness.context_position
             JOIN journal_events result ON result.source_id = context.source_id
               AND result.run_id = context.run_id
               AND result.session_id IS NOT DISTINCT FROM context.session_id
               AND result.observation #>> '{payload,kind}' = 'task_result'
               AND result.observation #>> '{payload,outcome}' = 'completed'
             JOIN journal_events start ON start.source_id = context.source_id
               AND start.run_id = context.run_id
               AND start.session_id IS NOT DISTINCT FROM context.session_id
               AND start.observation #>> '{payload,kind}' = 'task_started'
             WHERE witness.finding_revision = $1 AND result.position <= $2
               AND start.position < context.position AND context.position < result.position
               AND start.observation #>> '{payload,input,status}' = 'available'
               AND start.observation #>> '{payload,input,text}' IS NOT NULL
               AND (
                   jsonb_typeof(result.observation #> '{payload,output}') = 'string'
                   OR EXISTS (
                       SELECT FROM content_refs reference
                       JOIN content_objects body USING (content_id)
                       WHERE reference.source_id = result.source_id
                         AND reference.event_id = result.event_id AND reference.field = 'task_output'
                         AND body.verified AND body.source_complete AND body.byte_length <= 256 * 1024
                   )
               )
               AND witness.retrieval_position <= $2 AND witness.write_position <= $2
               AND ($3::text IS NULL OR (result.source_id = $3 AND result.event_id = $4))
               AND ($5::bigint IS NULL OR result.position = $5)
             ORDER BY result.position DESC, context.position ASC
             LIMIT $6",
        )
        .bind(revision)
        .bind(through)
        .bind(selected.map(|reference| reference.source_id.as_str()))
        .bind(selected.map(|reference| reference.event_id.as_str()))
        .bind(pinned_position)
        .bind(MAX_TASK_CHOICES)
        .fetch_all(&self.pool)
        .await?)
    }
}
