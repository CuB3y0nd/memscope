//! Scoped reads of the evidence captured for a task.

use memscope_protocol::{
    CapturedText, Observation, ObservationEvent, TaskAuthentication, TaskOutcome, TaskOutput,
};
use serde::Serialize;
use sqlx::Row;

use crate::cursors::{Cursor, CursorScope, MAX_PAGE_SIZE, PageRequest};
use crate::{Error, Journal, authorize};

/// The recorded evidence for one task within a registered source.
#[derive(Serialize)]
pub struct RunEvidence {
    /// Registered source that reported these observations.
    pub source_id: String,
    /// Stable task identity within the source.
    pub run_id: String,
    /// Session in which the task ran.
    pub session_id: String,
    /// Task entry evidence, if delivered.
    pub start: Option<RunStart>,
    /// Captured model request evidence, if delivered.
    pub context: Option<RunContext>,
    /// Captured task termination, if delivered.
    pub result: Option<RunResult>,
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
    /// Exact fragment, when available.
    pub fragment: Option<String>,
    /// Verified link to the original recall slot, when resolvable.
    pub retrieval: Option<VerifiedRecall>,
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
    /// Reads a task's evidence and resolves its context provenance in one database snapshot.
    ///
    /// Supply the registered Execution Hook source and its run ID. Missing
    /// observations remain absent independently. A resolved recall can still
    /// lack a verified origin write when the backend evidence is incomplete.
    ///
    /// # Errors
    /// Rejects an unauthorized or unavailable reference and reports storage failure.
    pub async fn run(&self, token: &str, source: &str, id: &str) -> Result<RunEvidence, Error> {
        authorize(token, &self.read_token)?;
        if source != self.sources.execution.id {
            return Err(Error::NotFound);
        }

        let rows = sqlx::query(
            r"SELECT e.observation, e.observation ->> 'session_id' AS session_id,
                     recall.retrieval_source_id, recall.retrieval_event_id,
                     recall.recall_position, recall.version_id
                FROM journal_events e
                LEFT JOIN verified_context_recalls recall
                  ON recall.source_id = e.source_id
                 AND recall.context_event_id = e.event_id
               WHERE e.source_id = $1 AND e.run_id = $2
                 AND e.observation #>> '{payload,kind}' IN ('task_started', 'context_use', 'task_result')",
        )
        .bind(source)
        .bind(id)
        .fetch_all(&self.pool)
        .await?;

        let first = rows.first().ok_or(Error::NotFound)?;
        let mut evidence = RunEvidence {
            source_id: source.to_owned(),
            run_id: id.to_owned(),
            session_id: first.try_get("session_id")?,
            start: None,
            context: None,
            result: None,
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
                ObservationEvent::ContextUse { fragment, .. } => {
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
                    evidence.context = Some(RunContext {
                        event_id,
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
                        event_id,
                        outcome,
                        model,
                        output,
                    });
                }
                _ => {}
            }
        }
        Ok(evidence)
    }

    /// Reads up to 100 verified uses of the exact historical version in receipt order, newest first.
    ///
    /// # Errors
    /// Rejects unauthorized or unknown versions and reports storage failure.
    pub async fn memory_uses(&self, token: &str, id: &str) -> Result<Vec<MemoryUse>, Error> {
        authorize(token, &self.read_token)?;
        let (_, rows) = self
            .read_memory_uses(id, None, i64::from(MAX_PAGE_SIZE))
            .await?;
        Ok(rows.into_iter().map(|(_, item)| item).collect())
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
