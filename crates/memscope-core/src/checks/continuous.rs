//! Admit committed, matching observations for active Continuous bindings.

use std::time::Duration;

use memscope_protocol::{EventRef, Observation, RuleRef};
use sqlx::types::Json;

use super::access::CheckActor;
use super::administration::{Binding, RuleError};
use super::evaluation::{Selection, register};
use crate::Journal;

/// Limit the work that holds a binding lock and a pool connection.
const BATCH_SIZE: u16 = 8;
const POLL_INTERVAL: Duration = Duration::from_millis(500);

/// A revision claimed with its durable progress and current committed cutoff.
#[derive(sqlx::FromRow)]
struct ClaimedBinding {
    rule_id: String,
    revision: i64,
    #[sqlx(flatten)]
    binding: Binding,
    journal_through: i64,
}

impl Journal {
    /// Process Continuous bindings while the Journal is serving.
    ///
    /// The worker reads committed observations and writes checks through the same
    /// Core path as Selected. It does not run inside observation ingestion.
    /// Semantic requests wait for independent review after registration.
    /// Progress and resulting checks commit together, so a failed batch can
    /// resume without skipping evidence or duplicating results.
    pub async fn watch_continuous_checks(&self) {
        let actor = CheckActor::owner("database:continuous-checks".to_owned());
        loop {
            match self.evaluate_continuous(&actor).await {
                Ok(true) => tokio::task::yield_now().await,
                Ok(false) => tokio::time::sleep(POLL_INTERVAL).await,
                Err(error) => {
                    eprintln!("MemScope could not process Continuous checks: {error}");
                    tokio::time::sleep(Duration::from_secs(2)).await;
                }
            }
        }
    }

    /// Claim a bounded range without blocking another worker or ingestion.
    /// The binding lock also serializes registration with revocation.
    async fn evaluate_continuous(&self, actor: &CheckActor) -> Result<bool, RuleError> {
        let mut tx = self.pool.begin().await?;
        let binding = sqlx::query_as::<_, ClaimedBinding>(
            "SELECT b.*, LEAST(j.position, COALESCE(b.superseded_through, j.position)) AS journal_through
             FROM rule_bindings b CROSS JOIN journal_cursor j
             WHERE j.singleton AND b.revoked_at IS NULL
               AND b.continuous_through < LEAST(j.position, COALESCE(b.superseded_through, j.position))
             ORDER BY b.continuous_through, b.rule_id LIMIT 1 FOR UPDATE OF b SKIP LOCKED",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let Some(claimed) = binding else {
            return Ok(false);
        };
        let previous = claimed
            .binding
            .continuous_through
            .ok_or(RuleError::Invalid)?;
        let events = sqlx::query_as::<_, (i64, Json<Observation>)>(
            "SELECT position, observation FROM journal_events
             WHERE source_id = $1 AND observation #>> '{payload,kind}' = $2
               AND position > $3 AND position <= $4
               AND ($2 <> 'state_observed' OR observation #> '{payload,members}' IS NOT NULL)
               AND (NOT $6 OR observation #>> '{payload,change}' = 'write')
             ORDER BY position LIMIT $5",
        )
        .bind(&claimed.binding.source_id)
        .bind(&claimed.binding.subject_kind)
        .bind(previous)
        .bind(claimed.journal_through)
        .bind(i64::from(BATCH_SIZE))
        .bind(claimed.binding.registered_check.is_some())
        .fetch_all(&mut *tx)
        .await?;

        if !events.is_empty() {
            let evaluator = claimed.binding.evaluator()?;
            let revision = claimed.revision.to_string();
            for (position, Json(event)) in &events {
                let selection = Selection {
                    rule: RuleRef {
                        id: claimed.rule_id.clone(),
                        revision: revision.clone(),
                    },
                    subject: EventRef {
                        source_id: claimed.binding.source_id.clone(),
                        event_id: event.event_id.clone(),
                    },
                    through: *position,
                    input: None,
                };
                register(
                    &mut tx,
                    actor,
                    &selection,
                    &claimed.binding,
                    &evaluator,
                    event,
                    None,
                )
                .await?;
            }
        }
        let processed = match events.last() {
            Some((position, _)) if events.len() == usize::from(BATCH_SIZE) => *position,
            _ => claimed.journal_through,
        };
        sqlx::query("UPDATE rule_bindings SET continuous_through = $2 WHERE rule_id = $1")
            .bind(claimed.rule_id)
            .bind(processed)
            .execute(&mut *tx)
            .await?;
        tx.commit().await?;
        Ok(true)
    }
}
