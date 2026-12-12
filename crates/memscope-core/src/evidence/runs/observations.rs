//! Projection of task observations within a previously authorized Journal read.

use memscope_protocol::{BusinessTime, CapturedText};
use memscope_protocol::{Observation, ObservationEvent, OperationInputs};
use serde::Deserialize;
use sqlx::{PgConnection, Row};

use super::{RunContext, RunContextMemory, VerifiedRecall};
use super::{RunEvidence, RunResult, RunStart, RunToolCall};
use crate::Error;
use crate::evidence::content::content_summaries;

const MAX_CONTEXT_REQUESTS: u8 = 8;
const MAX_TOOL_CALLS: u8 = 8;

/// A resolved slot and its position in the invocation's origin declarations.
#[derive(Deserialize)]
struct ResolvedOrigin {
    /// Index of the fragment in the invocation.
    memory_index: usize,
    /// Index of the claimed slot within that fragment.
    source_index: usize,
    /// Scoped link to the original recall evidence.
    recall: VerifiedRecall,
}

impl RunEvidence {
    /// Fill the task entry, model requests, tools, and terminal result at the
    /// selected cut. Content availability shares the caller's read snapshot.
    /// Return requests and tools in Journal order and mark earlier omissions.
    pub(super) async fn read_observations(
        &mut self,
        snapshot: &mut PgConnection,
        through: i64,
    ) -> Result<(), Error> {
        let source = self.source_id.as_str();
        // A retrieval can be visible before the version of its hit is known.
        let rows = sqlx::query(
            r"WITH run_events AS (
                  SELECT source_id, event_id, position, observation FROM journal_events
                   WHERE source_id = $1 AND run_id = $2 AND position <= $3
                     AND observation #>> '{payload,kind}' IN ('task_started', 'task_result')
                  UNION ALL
                  (SELECT source_id, event_id, position, observation FROM journal_events
                   WHERE source_id = $1 AND run_id = $2 AND position <= $3
                     AND observation #>> '{payload,kind}' = 'context_use'
                   ORDER BY position DESC LIMIT $4)
                  UNION ALL
                  (SELECT source_id, event_id, position, observation FROM journal_events
                   WHERE source_id = $1 AND run_id = $2 AND position <= $3
                     AND observation #>> '{payload,kind}' = 'operation'
                     AND observation #>> '{payload,name}' = 'tool'
                   ORDER BY position DESC LIMIT $5)
              )
              SELECT e.observation, COALESCE(origins.resolved, '[]') AS resolved
                FROM run_events e
                LEFT JOIN LATERAL (
                    SELECT jsonb_agg(jsonb_build_object(
                        'memory_index', recall.memory_index,
                        'source_index', recall.source_index,
                        'recall', jsonb_build_object(
                            'source_id', recall.retrieval_source_id,
                            'event_id', recall.retrieval_event_id,
                            'position', recall.recall_position,
                            'version_id', known_write.version_id
                        )
                    )) AS resolved
                    FROM verified_context_recalls recall
                    LEFT JOIN memory_versions known_write
                      ON known_write.source_id = recall.retrieval_source_id
                     AND known_write.version_id = recall.version_id
                     AND known_write.position <= $3
                    WHERE recall.source_id = e.source_id
                      AND recall.context_event_id = e.event_id
                      AND recall.retrieval_position <= $3
                ) origins ON e.observation #>> '{payload,kind}' = 'context_use'
               ORDER BY e.position DESC",
        )
        .bind(source)
        .bind(&self.run_id)
        .bind(through)
        .bind(i64::from(MAX_CONTEXT_REQUESTS) + 1)
        .bind(i64::from(MAX_TOOL_CALLS) + 1)
        .fetch_all(&mut *snapshot)
        .await?;

        for row in rows {
            let Observation {
                event_id,
                payload,
                authentication,
                request_context,
                ..
            } = serde_json::from_value(row.try_get("observation")?)?;
            match payload {
                ObservationEvent::TaskStarted { input, .. } => {
                    let business_time = request_context
                        .map(|context| context.business_time)
                        .filter(|time| matches_time_basis(time, source, &event_id, &input));
                    self.start = Some(RunStart {
                        event_id,
                        input,
                        authentication,
                        business_time,
                    });
                }
                ObservationEvent::ContextUse {
                    invocation_id,
                    model,
                    request,
                    response,
                    memories,
                    mapping_coverage,
                } => {
                    if self.contexts.len() == usize::from(MAX_CONTEXT_REQUESTS) {
                        self.contexts_truncated = true;
                        continue;
                    }
                    let mut memories: Vec<RunContextMemory> = memories
                        .into_iter()
                        .map(|memory| RunContextMemory {
                            injected: memory.injected,
                            sources: (0..memory.sources.len()).map(|_| None).collect(),
                        })
                        .collect();
                    let resolutions: sqlx::types::Json<Vec<ResolvedOrigin>> =
                        row.try_get("resolved")?;
                    for origin in resolutions.0 {
                        if let Some(slot) = memories
                            .get_mut(origin.memory_index)
                            .and_then(|memory| memory.sources.get_mut(origin.source_index))
                        {
                            *slot = Some(origin.recall);
                        }
                    }
                    self.contexts.push(RunContext {
                        contents: content_summaries(&mut *snapshot, source, &event_id).await?,
                        event_id,
                        invocation_id,
                        model,
                        request,
                        response,
                        memories,
                        mapping_coverage,
                    });
                }
                ObservationEvent::Operation {
                    status,
                    inputs:
                        OperationInputs::Tool {
                            tool_name,
                            arguments,
                        },
                    output,
                    ..
                } => {
                    if self.tools.len() == usize::from(MAX_TOOL_CALLS) {
                        self.tools_truncated = true;
                        continue;
                    }
                    self.tools.push(RunToolCall {
                        contents: content_summaries(&mut *snapshot, source, &event_id).await?,
                        event_id,
                        tool_name,
                        status,
                        arguments,
                        output,
                    });
                }
                ObservationEvent::TaskResult {
                    outcome, output, ..
                } => {
                    self.result = Some(RunResult {
                        contents: content_summaries(&mut *snapshot, source, &event_id).await?,
                        event_id,
                        outcome,
                        output,
                    });
                }
                _ => {}
            }
        }
        self.contexts.reverse();
        self.tools.reverse();
        Ok(())
    }
}

/// Resolve a date supported by the same authorized structured task entry.
///
/// Additional evidence-basis kinds require explicit resolution at this cut.
fn matches_time_basis(
    time: &BusinessTime,
    source: &str,
    event_id: &str,
    input: &CapturedText,
) -> bool {
    let CapturedText::Available { text } = input else {
        return false;
    };
    time.basis.source_id == source
        && time.basis.event_id == event_id
        && time.instant.is_none()
        && time.timezone.is_none()
        && time.date.as_deref().is_some_and(|date| {
            serde_json::from_str::<serde_json::Value>(text).is_ok_and(|request| {
                request
                    .get("reference_date")
                    .and_then(serde_json::Value::as_str)
                    == Some(date)
            })
        })
}
