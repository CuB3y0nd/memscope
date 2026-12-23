//! Admit a completed reply only when the exact reviewed version reached its model.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::investigation::InvestigationTask;
use sqlx::FromRow;

use crate::{Error, Journal};

const MAX_TASK_CHOICES: i64 = 8;
const MAX_CANDIDATE_SUBMISSIONS: i64 = 128;

#[derive(FromRow)]
pub(super) struct TaskChoice {
    pub(super) result_position: i64,
    pub(super) context_position: i64,
    pub(super) through: i64,
    result_source: String,
    result_event: String,
    recorded_at: String,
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
            recorded_at: task.recorded_at,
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
            "WITH candidates AS MATERIALIZED (
                 SELECT DISTINCT key.context_position, review.through AS review_through
                 FROM current_reviewed_memory_writes review
                 JOIN memory_versions version ON version.source_id = review.source_id
                   AND version.version_id = review.version_id
                 JOIN journal_events write ON write.position = version.position
                 JOIN context_memory_keys key ON key.source_id = version.source_id
                   AND key.native_id = version.native_id
                   AND (key.native_position IS NULL
                        OR key.native_position = (write.observation #>> '{payload,native_write,position}')::numeric)
                 JOIN journal_events context ON context.position = key.context_position
                 WHERE review.finding_revision = $1 AND key.context_position <= $2
                   AND (($3::text IS NULL AND $5::bigint IS NULL) OR EXISTS (
                        SELECT FROM journal_events selected
                        WHERE selected.source_id = context.source_id AND selected.run_id = context.run_id
                          AND (($3::text IS NOT NULL AND selected.source_id = $3 AND selected.event_id = $4)
                               OR selected.position = $5)
                   ))
                 ORDER BY key.context_position DESC LIMIT $7
             )
             SELECT DISTINCT ON (result.position)
                    result.position AS result_position, context.position AS context_position,
                    GREATEST(start.position, context.position, result.position,
                             witness.retrieval_position, witness.write_position,
                             candidates.review_through) AS through,
                    result.source_id AS result_source, result.event_id AS result_event,
                    to_jsonb(result.received_at) #>> '{}' AS recorded_at,
                    CASE WHEN start.observation #>> '{payload,input,status}' = 'available'
                         THEN left(start.observation #>> '{payload,input,text}', 1024)
                    END AS input
             FROM candidates
             CROSS JOIN LATERAL (
                 SELECT retrieval_position, write_position
                 FROM verified_finding_uses witness
                 WHERE witness.finding_revision = $1 AND witness.context_position = candidates.context_position
                   AND witness.retrieval_position <= $2 AND witness.write_position <= $2
                 LIMIT 1
             ) witness
             JOIN journal_events context ON context.position = candidates.context_position
             JOIN journal_events result ON result.source_id = context.source_id
               AND result.run_id = context.run_id
               AND result.session_id IS NOT DISTINCT FROM context.session_id
               AND result.observation #>> '{payload,kind}' = 'task_result'
               AND result.observation #>> '{payload,outcome}' = 'completed'
             JOIN journal_events start ON start.source_id = context.source_id
               AND start.run_id = context.run_id
               AND start.session_id IS NOT DISTINCT FROM context.session_id
               AND start.observation #>> '{payload,kind}' = 'task_started'
             WHERE result.position <= $2
               AND start.position <= $2 AND context.position <= $2
               AND start.producer_id = context.producer_id AND result.producer_id = context.producer_id
               AND start.producer_epoch = context.producer_epoch AND result.producer_epoch = context.producer_epoch
               AND start.producer_sequence < context.producer_sequence
               AND context.producer_sequence < result.producer_sequence
               AND start.observation #>> '{payload,input,status}' = 'available'
               AND start.observation #>> '{payload,input,text}' IS NOT NULL
               AND (
                   NULLIF(result.observation #> '{payload,output}', 'null'::jsonb) IS NOT NULL
                   OR EXISTS (
                       SELECT FROM content_refs reference
                       JOIN content_objects body USING (content_id)
                       WHERE reference.source_id = result.source_id
                         AND reference.event_id = result.event_id AND reference.field = 'task_output'
                         AND body.verified AND body.source_complete AND body.byte_length <= 256 * 1024
                   )
               )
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
        .bind(MAX_CANDIDATE_SUBMISSIONS)
        .fetch_all(&self.pool)
        .await?)
    }
}
