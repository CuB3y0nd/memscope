//! Scoped reads of the evidence captured for a task.

use memscope_protocol::{CapturedText, JournalPosition, Observation, ObservationEvent};
use memscope_protocol::{RunCaptureCoverage, TaskAuthentication, TaskOutcome, TaskOutput};
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, Row};

use super::ContentSummary;
use super::content::content_summaries;
use crate::journal::coverage::run_coverage;
use crate::journal::sources::authorize;
use crate::{Error, Journal};

const MAX_RECALL_SEARCHES: u8 = 5;
const MAX_CONTEXT_REQUESTS: u8 = 8;

/// The recorded evidence for one task within a registered source.
#[derive(Serialize)]
pub struct RunEvidence {
    /// Registered Execution Hook paired with the task's Backend Adapter.
    pub source_id: String,
    /// Stable task identity within the source.
    pub run_id: String,
    /// Session in which the task ran.
    pub session_id: String,
    /// Task entry evidence, if delivered.
    pub start: Option<RunStart>,
    /// Most recent observed model requests in ascending Journal receipt order.
    pub contexts: Vec<RunContext>,
    /// Older observed model requests exist outside this result.
    pub contexts_truncated: bool,
    /// Captured task termination, if delivered.
    pub result: Option<RunResult>,
    /// Bounded backend search evidence in the exact task and session.
    pub recalls: RunRecalls,
    /// Scoped producer reports at the same Journal cut as these observations.
    pub coverage: RunCaptureCoverage,
}

/// A bounded selection of search events recorded for a run.
#[derive(Default, Serialize)]
pub struct RunRecalls {
    /// Most recent search events by Journal receipt order.
    pub searches: Vec<RecordedRecall>,
    /// Older matching search events exist beyond the selected limit.
    pub truncated: bool,
}

/// The query and original ordered results of one recorded backend search.
#[derive(Serialize)]
pub struct RecordedRecall {
    /// Registered Backend Adapter source that recorded the search.
    pub source_id: String,
    /// Immutable event containing the original backend response.
    pub event_id: String,
    /// Exact query captured at the search boundary.
    pub query: String,
    /// Original response positions, including repeated hits.
    pub hits: Vec<RecordedRecallHit>,
}

/// One native hit and its verified historical version, when available.
#[derive(Deserialize, Serialize)]
pub struct RecordedRecallHit {
    /// Record identity reported by the native backend.
    pub native_id: String,
    /// Exact text returned by this search position.
    pub text: String,
    /// Original version when the source, identity, and text agree.
    pub version_id: Option<String>,
}

/// Input evidence captured at the task entry.
#[derive(Serialize)]
pub struct RunStart {
    /// Immutable event that captured the task entry.
    pub event_id: String,
    /// Captured input or its missing-evidence status.
    pub input: CapturedText,
    /// Credential-free authentication evidence in the start event, when available.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub authentication: Option<TaskAuthentication>,
}

/// Context evidence captured at the model client's request boundary.
#[derive(Serialize)]
pub struct RunContext {
    /// Immutable event that captured the fragment.
    pub event_id: String,
    /// Actual model invocation identified by the Execution Hook.
    pub invocation_id: String,
    /// Exact fragment, when available.
    pub fragment: Option<String>,
    /// Verified link to the original recall slot, when resolvable.
    pub retrieval: Option<VerifiedRecall>,
    /// Separately stored context evidence owned by this event.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub contents: Vec<ContentSummary>,
}

/// A verified link to one slot in an observed retrieval.
#[derive(Serialize)]
pub struct VerifiedRecall {
    /// Registered Backend Adapter source that reported the retrieval.
    pub source_id: String,
    /// Event containing the original ordered recall list.
    pub event_id: String,
    /// Zero-based position in the native response.
    pub position: i32,
    /// Exact historical version, when verified.
    pub version_id: Option<String>,
}

/// The observed task termination and available output.
#[derive(Serialize)]
pub struct RunResult {
    /// Immutable event that captured the termination.
    pub event_id: String,
    /// Observed termination at the task boundary.
    pub outcome: TaskOutcome,
    /// Model identifier reported by the capture producer, when available.
    pub model: Option<String>,
    /// Structured output in the Target's vocabulary, when available.
    pub output: Option<TaskOutput>,
    /// Separately stored output evidence owned by this event.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub contents: Vec<ContentSummary>,
}

impl Journal {
    /// Reads the latest observed task evidence in the registered Execution Hook.
    ///
    /// # Errors
    /// Rejects an unauthorized or unavailable reference and reports storage failure.
    pub async fn run(&self, token: &str, source: &str, id: &str) -> Result<RunEvidence, Error> {
        self.run_at(token, source, id, None).await
    }

    /// Reads authorized task observations and delivery reports through a Journal cut.
    ///
    /// With no requested cut, the read uses the current committed position.
    /// A run exists in this view once an observation establishes its binding.
    /// Later recall or writes cannot resolve evidence at an earlier position.
    /// Content availability is checked in the database snapshot of this read.
    /// The read uses Journal storage and does not invoke the Target.
    ///
    /// # Errors
    /// Rejects unauthorized or unavailable references and cut positions beyond
    /// the committed Journal. Propagates storage and decoding failures.
    pub async fn run_at(
        &self,
        token: &str,
        source: &str,
        id: &str,
        requested_cut: Option<JournalPosition>,
    ) -> Result<RunEvidence, Error> {
        authorize(token, &self.read_token)?;
        if source != self.sources.execution.id {
            return Err(Error::NotFound);
        }

        let mut snapshot = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *snapshot)
            .await?;
        let requested_cut = requested_cut.map(JournalPosition::get);
        // A binding supplies the session. An observation within the cut establishes visibility.
        let (current, session_id): (i64, Option<String>) = sqlx::query_as(
            "SELECT watermark.position, visible.session_id
               FROM journal_cursor watermark
               LEFT JOIN LATERAL (
                   SELECT binding.session_id FROM run_bindings binding
                    WHERE binding.run_id = $1
                      AND EXISTS (
                          SELECT 1 FROM journal_events observed
                           WHERE observed.run_id = binding.run_id
                             AND observed.source_id IN ($3, $4)
                             AND observed.position <= COALESCE($2, watermark.position)
                      )
               ) visible ON TRUE",
        )
        .bind(id)
        .bind(requested_cut)
        .bind(source)
        .bind(&self.sources.backend.id)
        .fetch_one(&mut *snapshot)
        .await?;
        let through = requested_cut.unwrap_or(current);
        if through > current {
            return Err(Error::InvalidEvidenceRequest);
        }
        let session_id = session_id.ok_or(Error::NotFound)?;
        let coverage = run_coverage(
            &mut snapshot,
            &self.sources.backend.id,
            source,
            id,
            &session_id,
            through,
        )
        .await?;
        // The view verifies the relationship against retained evidence. Bound both linked records here.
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
              )
              SELECT e.observation,
                     recall.retrieval_source_id, recall.retrieval_event_id,
                     recall.recall_position, known_write.version_id
                FROM run_events e
                LEFT JOIN verified_context_recalls recall
                  ON recall.source_id = e.source_id
                 AND recall.context_event_id = e.event_id
                 AND recall.retrieval_position <= $3
                LEFT JOIN memory_versions known_write
                  ON known_write.source_id = recall.retrieval_source_id
                 AND known_write.version_id = recall.version_id
                 AND known_write.position <= $3
               ORDER BY e.position DESC",
        )
        .bind(source)
        .bind(id)
        .bind(through)
        .bind(i64::from(MAX_CONTEXT_REQUESTS) + 1)
        .fetch_all(&mut *snapshot)
        .await?;

        let mut evidence = RunEvidence {
            source_id: source.to_owned(),
            run_id: id.to_owned(),
            session_id,
            start: None,
            contexts: Vec::new(),
            contexts_truncated: false,
            result: None,
            recalls: RunRecalls::default(),
            coverage,
        };
        for row in rows {
            let Observation {
                event_id,
                payload,
                authentication,
                ..
            } = serde_json::from_value(row.try_get("observation")?)?;
            match payload {
                ObservationEvent::TaskStarted { input, .. } => {
                    evidence.start = Some(RunStart {
                        event_id,
                        input,
                        authentication,
                    });
                }
                ObservationEvent::ContextUse {
                    invocation_id,
                    fragment,
                    ..
                } => {
                    if evidence.contexts.len() == usize::from(MAX_CONTEXT_REQUESTS) {
                        evidence.contexts_truncated = true;
                        continue;
                    }
                    let retrieval_source: Option<String> = row.try_get("retrieval_source_id")?;
                    let retrieval = if let Some(source_id) = retrieval_source {
                        Some(VerifiedRecall {
                            source_id,
                            event_id: row.try_get("retrieval_event_id")?,
                            position: row.try_get("recall_position")?,
                            version_id: row.try_get("version_id")?,
                        })
                    } else {
                        None
                    };
                    evidence.contexts.push(RunContext {
                        contents: content_summaries(&mut *snapshot, source, &event_id).await?,
                        event_id,
                        invocation_id,
                        fragment,
                        retrieval,
                    });
                }
                ObservationEvent::TaskResult {
                    outcome,
                    model,
                    output,
                    ..
                } => {
                    evidence.result = Some(RunResult {
                        contents: content_summaries(&mut *snapshot, source, &event_id).await?,
                        event_id,
                        outcome,
                        model,
                        output,
                    });
                }
                _ => {}
            }
        }
        evidence.contexts.reverse();
        evidence.recalls = read_run_recalls(
            &mut snapshot,
            &self.sources.backend.id,
            id,
            &evidence.session_id,
            through,
        )
        .await?;
        snapshot.commit().await?;
        Ok(evidence)
    }
}

/// Read matching backend searches and resolve their original writes at the selected cut.
async fn read_run_recalls(
    snapshot: &mut PgConnection,
    source: &str,
    run: &str,
    session: &str,
    through: i64,
) -> Result<RunRecalls, Error> {
    let rows = sqlx::query(
        r"SELECT recall.event_id, recall.observation #>> '{payload,query}' AS query,
                 COALESCE((SELECT jsonb_agg(jsonb_build_object(
                                'native_id', hit.native_id,
                                'text', hit.body,
                                'version_id', hit.version_id
                            ) ORDER BY hit.ordinality)
                     FROM resolve_recall_slots($1, recall.observation #> '{payload,hits}', $4)
                          hit), '[]') AS hits
            FROM (
                SELECT event_id, observation, position FROM journal_events
                 WHERE source_id = $1 AND run_id = $2 AND observation ->> 'session_id' = $3
                   AND observation #>> '{payload,kind}' = 'retrieval' AND position <= $4
                 ORDER BY position DESC LIMIT $5
            ) recall
            ORDER BY recall.position DESC",
    )
    .bind(source)
    .bind(run)
    .bind(session)
    .bind(through)
    .bind(i64::from(MAX_RECALL_SEARCHES) + 1)
    .fetch_all(snapshot)
    .await?;
    let truncated = rows.len() > usize::from(MAX_RECALL_SEARCHES);
    let searches = rows
        .into_iter()
        .take(usize::from(MAX_RECALL_SEARCHES))
        .map(|row| {
            Ok(RecordedRecall {
                source_id: source.to_owned(),
                event_id: row.try_get("event_id")?,
                query: row.try_get("query")?,
                hits: row.try_get::<sqlx::types::Json<_>, _>("hits")?.0,
            })
        })
        .collect::<Result<Vec<_>, Error>>()?;
    Ok(RunRecalls {
        searches,
        truncated,
    })
}
