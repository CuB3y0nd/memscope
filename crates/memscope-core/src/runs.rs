//! Scoped reads of the evidence captured for a task.

use memscope_protocol::{
    CapturedText, Observation, ObservationEvent, RunCaptureCoverage, TaskAuthentication,
    TaskOutcome, TaskOutput,
};
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, Row};

use crate::content::content_summaries;
use crate::coverage::run_coverage;
use crate::cursors::{Cursor, CursorScope, PageRequest};
use crate::{ContentSummary, Error, Journal, authorize};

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

/// A captured model request linked to the exact memory version it used.
#[derive(Serialize)]
pub struct MemoryUse {
    /// Registered Execution Hook source of the run and context event.
    pub source_id: String,
    /// Stable task identifier within the source.
    pub run_id: String,
    /// Session associated with the request.
    pub session_id: String,
    /// Immutable context event that recorded this use.
    pub context_event_id: String,
    /// Journal position of the context event, encoded as a decimal string.
    pub position: String,
    /// UTC server receipt time of the context event.
    pub received_at: String,
}

/// One page of verified uses at a fixed Journal boundary.
#[derive(Serialize)]
pub struct MemoryUsePage {
    /// Recorded uses in descending Journal position.
    pub uses: Vec<MemoryUse>,
    /// Inclusive Journal knowledge boundary encoded as a decimal string.
    pub through: String,
    /// Opaque continuation, when more uses exist within the boundary.
    pub next_cursor: Option<String>,
}

impl Journal {
    /// Reads task evidence and native recall for its session in one database snapshot.
    ///
    /// Supply the registered Execution Hook source and its run ID. Missing
    /// observations remain absent independently. A resolved recall can still
    /// lack a verified origin write when the backend evidence is incomplete.
    /// Coverage includes only reports naming the exact bound task and session.
    /// The read only uses Journal storage and never invokes the Target.
    ///
    /// # Errors
    /// Rejects an unauthorized or unavailable reference and reports storage failure.
    pub async fn run(&self, token: &str, source: &str, id: &str) -> Result<RunEvidence, Error> {
        authorize(token, &self.read_token)?;
        if source != self.sources.execution.id {
            return Err(Error::NotFound);
        }

        let mut snapshot = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *snapshot)
            .await?;
        let (session_id, through): (String, i64) = sqlx::query_as(
            "SELECT session_id, position FROM run_bindings CROSS JOIN journal_cursor WHERE run_id = $1",
        )
        .bind(id)
        .fetch_optional(&mut *snapshot)
        .await?
        .ok_or(Error::NotFound)?;
        let coverage = run_coverage(
            &mut snapshot,
            &self.sources.backend.id,
            source,
            id,
            &session_id,
            through,
        )
        .await?;
        let rows = sqlx::query(
            r"WITH run_events AS (
                  SELECT source_id, event_id, position, observation FROM journal_events
                   WHERE source_id = $1 AND run_id = $2
                     AND observation #>> '{payload,kind}' IN ('task_started', 'task_result')
                  UNION ALL
                  (SELECT source_id, event_id, position, observation FROM journal_events
                   WHERE source_id = $1 AND run_id = $2
                     AND observation #>> '{payload,kind}' = 'context_use'
                   ORDER BY position DESC LIMIT $3)
              )
              SELECT e.observation,
                     recall.retrieval_source_id, recall.retrieval_event_id,
                     recall.recall_position, recall.version_id
                FROM run_events e
                LEFT JOIN verified_context_recalls recall
                  ON recall.source_id = e.source_id
                 AND recall.context_event_id = e.event_id
               ORDER BY e.position DESC",
        )
        .bind(source)
        .bind(id)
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
        )
        .await?;
        snapshot.commit().await?;
        Ok(evidence)
    }

    /// Opens a fixed historical page or continues a previous page of verified memory uses.
    ///
    /// # Errors
    /// Rejects unauthorized or unknown versions, invalid limits or cursors, and storage failure.
    pub async fn memory_use_page(
        &self,
        token: &str,
        id: &str,
        limit: Option<u8>,
        after: Option<&str>,
    ) -> Result<MemoryUsePage, Error> {
        authorize(token, &self.read_token)?;
        let scope = CursorScope::MemoryUses {
            source: &self.sources.backend.id,
            version: id,
        };
        let page = PageRequest::open(&self.cursor_key, scope, limit, after)?;
        let (through, rows) = self
            .read_memory_uses(id, page.cursor(), page.fetch_count())
            .await?;
        let (uses, next_cursor) = page.finish(rows, through, &self.cursor_key, scope)?;
        Ok(MemoryUsePage {
            uses,
            through: through.to_string(),
            next_cursor,
        })
    }

    /// Read only context observations that resolve to the exact version.
    ///
    /// Both the recall and submitted context must be visible at the query's
    /// cutoff. The version can exist and have no verified uses.
    async fn read_memory_uses(
        &self,
        id: &str,
        cursor: Option<&Cursor>,
        fetch: i64,
    ) -> Result<(i64, Vec<(i64, MemoryUse)>), Error> {
        let rows = sqlx::query(
            r"SELECT usage.source_id, usage.run_id, usage.session_id, usage.context_event_id,
                     usage.context_position AS position,
                     COALESCE($3::bigint, watermark.position) AS through,
                     to_char(usage.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS received_at
                FROM memory_versions version
                JOIN journal_events capture
                  ON capture.source_id = version.source_id AND capture.position = version.position
                CROSS JOIN journal_cursor watermark
                LEFT JOIN LATERAL (
                    SELECT source_id, run_id, session_id, context_event_id, context_position, received_at
                      FROM verified_context_recalls evidence
                     WHERE evidence.retrieval_source_id = version.source_id
                       AND evidence.recall_hits @> jsonb_build_array(
                           jsonb_build_object('mutation_event_id', capture.event_id)
                       )
                       AND evidence.version_id = version.version_id
                       AND evidence.context_position <= COALESCE($3, watermark.position)
                       AND evidence.retrieval_position <= COALESCE($3, watermark.position)
                       AND ($4::bigint IS NULL OR evidence.context_position < $4)
                     ORDER BY context_position DESC
                     LIMIT $5
                ) usage ON true
               WHERE version.source_id = $1 AND version.version_id = $2
                 AND version.position <= COALESCE($3, watermark.position)
               ORDER BY usage.context_position DESC",
        )
        .bind(&self.sources.backend.id)
        .bind(id)
        .bind(cursor.map(|value| value.through))
        .bind(cursor.map(|value| value.before))
        .bind(fetch)
        .fetch_all(&self.pool)
        .await?;
        let through = rows.first().ok_or(Error::NotFound)?.try_get("through")?;
        let mut uses = Vec::with_capacity(rows.len());
        for row in rows {
            if let Some(run_id) = row.try_get("run_id")? {
                let position: i64 = row.try_get("position")?;
                uses.push((
                    position,
                    MemoryUse {
                        source_id: row.try_get("source_id")?,
                        run_id,
                        session_id: row.try_get("session_id")?,
                        context_event_id: row.try_get("context_event_id")?,
                        position: position.to_string(),
                        received_at: row.try_get("received_at")?,
                    },
                ));
            }
        }
        Ok((through, uses))
    }
}

/// Establish or check the session shared by both registered capture sources.
///
/// The caller holds the Journal append lock for this transaction, so another
/// append cannot establish a different binding between the lookup and insert.
pub(crate) async fn bind_run(
    transaction: &mut PgConnection,
    run_id: &str,
    session_id: &str,
) -> Result<(), Error> {
    let existing: Option<String> =
        sqlx::query_scalar("SELECT session_id FROM run_bindings WHERE run_id = $1")
            .bind(run_id)
            .fetch_optional(&mut *transaction)
            .await?;
    if let Some(bound) = existing {
        return if bound == session_id {
            Ok(())
        } else {
            Err(Error::Conflict)
        };
    }
    sqlx::query("INSERT INTO run_bindings (run_id, session_id) VALUES ($1, $2)")
        .bind(run_id)
        .bind(session_id)
        .execute(transaction)
        .await?;
    Ok(())
}

/// Read only matching backend searches and verify each slot against its original write.
async fn read_run_recalls(
    snapshot: &mut PgConnection,
    source: &str,
    run: &str,
    session: &str,
) -> Result<RunRecalls, Error> {
    let rows = sqlx::query(
        r"SELECT recall.event_id, recall.observation #>> '{payload,query}' AS query,
                 COALESCE((SELECT jsonb_agg(jsonb_build_object(
                                'native_id', hit.native_id,
                                'text', hit.body,
                                'version_id', hit.version_id
                            ) ORDER BY hit.ordinality)
                     FROM resolve_recall_slots($1, recall.observation #> '{payload,hits}', NULL)
                          hit), '[]') AS hits
            FROM (
                SELECT event_id, observation, position FROM journal_events
                 WHERE source_id = $1 AND run_id = $2 AND observation ->> 'session_id' = $3
                   AND observation #>> '{payload,kind}' = 'retrieval'
                 ORDER BY position DESC LIMIT $4
            ) recall
            ORDER BY recall.position DESC",
    )
    .bind(source)
    .bind(run)
    .bind(session)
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
