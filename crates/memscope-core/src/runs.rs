//! Scoped reads of the context and result captured for a task.

use memscope_protocol::{Observation, ObservationEvent, SupportDecision};
use serde::Serialize;
use sqlx::Row;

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
                     recalled.event_id AS retrieval_event_id, v.version_id
                FROM journal_events e
                LEFT JOIN LATERAL (
                    SELECT r.event_id, hit.value
                      FROM journal_events r
                     CROSS JOIN LATERAL (
                         SELECT (r.observation #> '{payload,hits}')
                              -> (e.observation #>> '{payload,retrieval,position}')::int AS value
                     ) hit
                     WHERE r.source_id = e.source_id
                       AND r.event_id = e.observation #>> '{payload,retrieval,event_id}'
                       AND r.observation #>> '{payload,kind}' = 'retrieval'
                       AND r.observation ->> 'session_id' = e.observation ->> 'session_id'
                       AND hit.value ->> 'native_id' = e.observation #>> '{payload,retrieval,native_id}'
                       AND hit.value ->> 'text' = e.observation #>> '{payload,fragment}'
                ) recalled ON true
                LEFT JOIN memory_versions v ON v.source_id = e.source_id
                     AND v.version_id = recalled.value ->> 'mutation_event_id'
                     AND v.native_id = recalled.value ->> 'native_id'
                     AND v.body = recalled.value ->> 'text'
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
}
