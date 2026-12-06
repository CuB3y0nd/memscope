//! Scoped reads of the context and result captured for a task.

use memscope_protocol::{Observation, ObservationEvent, SupportDecision};
use serde::Serialize;
use sqlx::Row;

use crate::cursors::{Cursor, MAX_PAGE_SIZE};
use crate::{Error, Journal, SOURCE, authorize};

/// The recorded evidence for one task within a registered source.
#[derive(Serialize)]
pub struct RunEvidence {
    /// Registered source that reported these observations.
    pub source_id: String,
    /// Stable task identity within the source.
    pub run_id: String,
    /// Session in which the task ran.
    pub session_id: String,
    /// Captured model request evidence, if delivered.
    pub context: Option<RunContext>,
    /// Structured model outcome, if delivered.
    pub result: Option<RunResult>,
}

/// Subscription text observed at the model client.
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
    /// Event containing the original ordered recall list.
    pub event_id: String,
    /// Zero-based position in the native response.
    pub position: u8,
    /// Exact historical version, when verified.
    pub version_id: Option<String>,
}

/// Actual structured response recorded for the support task.
#[derive(Serialize)]
pub struct RunResult {
    /// Immutable event that captured the response.
    pub event_id: String,
    /// Model that supplied the response.
    pub model: String,
    /// Recorded model decision.
    pub decision: SupportDecision,
}

/// A captured model request linked to the exact memory version it used.
#[derive(Serialize)]
pub struct MemoryUse {
    /// Registered source of the run and version.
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
    /// Reads the context and outcome of a task, resolving provenance from one database snapshot.
    ///
    /// # Errors
    /// Rejects an unauthorized or unavailable reference and reports storage failure.
    pub async fn run(&self, token: &str, source: &str, id: &str) -> Result<RunEvidence, Error> {
        authorize(token, &self.read_token)?;
        if source != SOURCE {
            return Err(Error::NotFound);
        }

        let rows = sqlx::query(
            r"SELECT e.observation, e.observation ->> 'session_id' AS session_id,
                     recall.retrieval_event_id, recall.version_id
                FROM journal_events e
                LEFT JOIN verified_context_recalls recall
                  ON recall.source_id = e.source_id
                 AND recall.context_event_id = e.event_id
               WHERE e.source_id = $1 AND e.run_id = $2",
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
            context: None,
            result: None,
        };
        for row in rows {
            let Observation {
                event_id, payload, ..
            } = serde_json::from_value(row.try_get("observation")?)?;
            match payload {
                ObservationEvent::ContextUse {
                    fragment,
                    retrieval,
                    ..
                } => {
                    let verified_id: Option<String> = row.try_get("retrieval_event_id")?;
                    let version_id: Option<String> = row.try_get("version_id")?;
                    let retrieval =
                        verified_id
                            .zip(retrieval)
                            .map(|(event_id, reference)| VerifiedRecall {
                                event_id,
                                position: reference.position,
                                version_id,
                            });
                    evidence.context = Some(RunContext {
                        event_id,
                        fragment,
                        retrieval,
                    });
                }
                ObservationEvent::TaskResult {
                    model, decision, ..
                } => {
                    evidence.result = Some(RunResult {
                        event_id,
                        model,
                        decision,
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
        if limit.is_some_and(|value| !(1..=MAX_PAGE_SIZE).contains(&value)) {
            return Err(Error::InvalidPageSize);
        }
        let cursor = after
            .map(|cursor| Cursor::decode(cursor, &self.cursor_key, id))
            .transpose()?;
        let limit = match cursor.as_ref() {
            Some(cursor) if limit.is_none_or(|value| cursor.limit == value) => cursor.limit,
            Some(_) => return Err(Error::InvalidCursor),
            None => limit.unwrap_or(20),
        };
        let (through, mut rows) = self
            .read_memory_uses(id, cursor.as_ref(), i64::from(limit) + 1)
            .await?;
        let next_cursor = if rows.len() > usize::from(limit) {
            rows.truncate(usize::from(limit));
            rows.last()
                .map(|(position, _)| {
                    Cursor {
                        through,
                        before: *position,
                        limit,
                    }
                    .encode(&self.cursor_key, id)
                })
                .transpose()?
        } else {
            None
        };
        Ok(MemoryUsePage {
            uses: rows.into_iter().map(|(_, item)| item).collect(),
            through: through.to_string(),
            next_cursor,
        })
    }

    async fn read_memory_uses(
        &self,
        id: &str,
        cursor: Option<&Cursor>,
        fetch: i64,
    ) -> Result<(i64, Vec<(i64, MemoryUse)>), Error> {
        let rows = sqlx::query(
            r"SELECT usage.run_id, usage.session_id, usage.context_event_id,
                     usage.context_position AS position,
                     COALESCE($3::bigint, watermark.position) AS through,
                     to_char(usage.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS received_at
                FROM memory_versions version
                CROSS JOIN journal_cursor watermark
                LEFT JOIN LATERAL (
                    SELECT run_id, session_id, context_event_id, context_position, received_at
                      FROM verified_context_recalls evidence
                     WHERE evidence.source_id = version.source_id
                       AND evidence.recall_hits @> jsonb_build_array(
                           jsonb_build_object('mutation_event_id', version.version_id)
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
        .bind(SOURCE)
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
                        source_id: SOURCE.to_owned(),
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
