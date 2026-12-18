//! Admit committed, matching observations for active Continuous bindings.

use std::time::Duration;

use memscope_protocol::check::{CheckPreset, CheckRef};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::observation::Observation;
use sqlx::types::Json;

use super::{Selection, register};
use crate::Journal;
use crate::checks::access::CheckActor;
use crate::checks::administration::{Binding, CheckError, subject};

/// Limit the work that holds a binding lock and a pool connection.
const BATCH_SIZE: u16 = 8;
const POLL_INTERVAL: Duration = Duration::from_millis(500);

/// A revision claimed with its durable progress and current committed cutoff.
#[derive(sqlx::FromRow)]
struct ClaimedBinding {
    approval_id: String,
    revision: i64,
    #[sqlx(flatten)]
    binding: Binding,
    journal_through: i64,
}

/// One earlier registration whose exact supplying request has become readable.
#[derive(sqlx::FromRow)]
struct WaitingWrite {
    registration_id: String,
    event_id: String,
    #[sqlx(flatten)]
    approval: ClaimedBinding,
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

    /// Give both new observations and new evidence a turn under sustained traffic.
    async fn evaluate_continuous(&self, actor: &CheckActor) -> Result<bool, CheckError> {
        let admitted = self.admit_observations(actor).await?;
        let revisited = self.revisit_write(actor).await?;
        Ok(admitted || revisited)
    }

    /// Claim a bounded range without blocking another worker or ingestion.
    /// The binding lock also serializes registration with revocation.
    async fn admit_observations(&self, actor: &CheckActor) -> Result<bool, CheckError> {
        let mut tx = self.pool.begin().await?;
        let binding = sqlx::query_as::<_, ClaimedBinding>(
            "SELECT b.*, LEAST(j.position, COALESCE(b.superseded_through, j.position)) AS journal_through
             FROM check_bindings b CROSS JOIN journal_cursor j
             WHERE j.singleton AND b.revoked_at IS NULL
               AND b.continuous_through < LEAST(j.position, COALESCE(b.superseded_through, j.position))
             ORDER BY b.continuous_through, b.approval_id LIMIT 1 FOR UPDATE OF b SKIP LOCKED",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let Some(claimed) = binding else {
            return Ok(false);
        };
        let previous = claimed
            .binding
            .continuous_through
            .ok_or(CheckError::Invalid)?;
        let events = sqlx::query_as::<_, (i64, Json<Observation>)>(
            "SELECT position, observation FROM journal_events
             WHERE source_id = $1 AND observation #>> '{payload,kind}' = $2
               AND position > $3 AND position <= $4
               AND (NOT $6 OR observation #>> '{payload,change}' = 'write')
             ORDER BY position LIMIT $5",
        )
        .bind(&claimed.binding.source_id)
        .bind(&claimed.binding.subject_kind)
        .bind(previous)
        .bind(claimed.journal_through)
        .bind(i64::from(BATCH_SIZE))
        .bind(claimed.binding.profile.preset == CheckPreset::SourceFidelity)
        .fetch_all(&mut *tx)
        .await?;

        if !events.is_empty() {
            claimed.binding.verify_definition()?;
            let revision = claimed.revision.to_string();
            for (position, Json(event)) in &events {
                let selection = Selection {
                    check: CheckRef {
                        id: claimed.approval_id.clone(),
                        revision: revision.clone(),
                    },
                    subject: EventRef {
                        source_id: claimed.binding.source_id.clone(),
                        event_id: event.event_id.clone(),
                    },
                    through: *position,
                    input: None,
                };
                register(&mut tx, actor, &selection, &claimed.binding, event, None).await?;
            }
        }
        let processed = match events.last() {
            Some((position, _)) if events.len() == usize::from(BATCH_SIZE) => *position,
            _ => claimed.journal_through,
        };
        sqlx::query("UPDATE check_bindings SET continuous_through = $2 WHERE approval_id = $1")
            .bind(claimed.approval_id)
            .bind(processed)
            .execute(&mut *tx)
            .await?;
        tx.commit().await?;
        Ok(true)
    }

    /// Drain one exact dependency per transaction. A large extraction cannot
    /// hold locks across all of its writes. Missing bodies wait for a new signal.
    async fn revisit_write(&self, actor: &CheckActor) -> Result<bool, CheckError> {
        let mut tx = self.pool.begin().await?;
        let change = sqlx::query_as::<_, (i64, String, String)>(
            "SELECT change_id, source_id, event_id FROM check_source_changes
             ORDER BY change_id LIMIT 1 FOR UPDATE SKIP LOCKED",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let Some((id, source, extraction)) = change else {
            return Ok(false);
        };
        let waiting = sqlx::query_as::<_, WaitingWrite>(
            "SELECT r.registration_id, r.event_id, b.*, j.position AS journal_through
             FROM check_registrations r JOIN check_bindings b USING (approval_id)
             JOIN journal_events e ON e.source_id = r.source_id AND e.event_id = r.awaiting_extraction
             JOIN verified_model_requests request ON request.position = e.position
             CROSS JOIN journal_cursor j
             WHERE j.singleton AND e.position <= j.position AND r.source_id = $1
               AND r.awaiting_extraction = $2 AND b.registered_check = 'source_fidelity'
               AND b.revoked_at IS NULL AND b.superseded_through IS NULL
               AND b.continuous_through IS NOT NULL
             ORDER BY r.registration_id LIMIT 1 FOR UPDATE OF b, r",
        )
        .bind(&source)
        .bind(extraction)
        .fetch_optional(&mut *tx)
        .await?;
        if let Some(waiting) = waiting {
            let approval = waiting.approval;
            approval.binding.verify_definition()?;
            let selection = Selection {
                check: CheckRef {
                    id: approval.approval_id,
                    revision: approval.revision.to_string(),
                },
                subject: EventRef {
                    source_id: source,
                    event_id: waiting.event_id,
                },
                through: approval.journal_through,
                input: None,
            };
            let event = subject(
                &mut tx,
                &approval.binding,
                &selection.subject,
                selection.through,
            )
            .await?;
            register(&mut tx, actor, &selection, &approval.binding, &event, None).await?;
            sqlx::query("UPDATE check_registrations SET awaiting_extraction = NULL WHERE registration_id = $1")
                .bind(waiting.registration_id)
                .execute(&mut *tx)
                .await?;
        } else {
            sqlx::query("DELETE FROM check_source_changes WHERE change_id = $1")
                .bind(id)
                .execute(&mut *tx)
                .await?;
        }
        tx.commit().await?;
        Ok(true)
    }
}
