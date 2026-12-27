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

/// A previously scanned change whose trusted task entry arrived later.
#[derive(sqlx::FromRow)]
struct WaitingTransition {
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
        let revisited = self.revisit_source(actor).await?;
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
            "SELECT position, observation FROM journal_events candidate
             WHERE source_id = $1 AND observation #>> '{payload,kind}' = $2
               AND position > $3 AND position <= $4
               AND CASE $6
                   WHEN 'source_fidelity' THEN observation #>> '{payload,change}' = 'write'
                       AND observation #>> '{payload,extraction_event_id}' IS NOT NULL
                   WHEN 'state_transition' THEN observation #>> '{payload,change}' = 'write'
                       AND (observation #>> '{payload,native_write,update}' IN ('true', 'false')
                            OR observation #> '{payload,native_write,previous}' IS NOT NULL)
                       AND EXISTS (
                           SELECT FROM trusted_change_notices notice
                           WHERE candidate.run_id = notice.run_id AND candidate.session_id = notice.session_id
                             AND notice.position <= $4
                       )
                   ELSE true
               END
             ORDER BY position LIMIT $5",
        )
        .bind(&claimed.binding.source_id)
        .bind(&claimed.binding.subject_kind)
        .bind(previous)
        .bind(claimed.journal_through)
        .bind(i64::from(BATCH_SIZE))
        .bind(claimed.binding.profile.key)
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
                    through: if claimed.binding.profile.preset == CheckPreset::StateTransition {
                        claimed.journal_through
                    } else {
                        *position
                    },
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
    async fn revisit_source(&self, actor: &CheckActor) -> Result<bool, CheckError> {
        let mut tx = self.pool.begin().await?;
        let change = sqlx::query_as::<_, (i64, String, String)>(
            "SELECT change_id, source_id, event_id FROM check_source_changes
             ORDER BY change_id LIMIT 1 FOR UPDATE SKIP LOCKED",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let Some((id, source, event_id)) = change else {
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
        .bind(&event_id)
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
        } else if !Self::admit_late_transition(&mut tx, actor, &source, &event_id).await? {
            sqlx::query("DELETE FROM check_source_changes WHERE change_id = $1")
                .bind(id)
                .execute(&mut *tx)
                .await?;
        }
        tx.commit().await?;
        Ok(true)
    }

    /// Revisit a change only when its exact trusted entry becomes available.
    /// The ordinary cursor owns writes it has yet to reach.
    async fn admit_late_transition(
        tx: &mut sqlx::PgConnection,
        actor: &CheckActor,
        source: &str,
        event_id: &str,
    ) -> Result<bool, CheckError> {
        let waiting = sqlx::query_as::<_, WaitingTransition>(
            "SELECT candidate.event_id, b.*, j.position AS journal_through
             FROM trusted_change_notices notice
             JOIN journal_events candidate
               ON candidate.run_id = notice.run_id AND candidate.session_id = notice.session_id
             JOIN check_bindings b ON b.source_id = candidate.source_id
             CROSS JOIN journal_cursor j
             WHERE j.singleton AND notice.source_id = $1 AND notice.event_id = $2
               AND notice.position <= j.position
               AND b.registered_check = 'state_transition'
               AND b.revoked_at IS NULL AND b.superseded_through IS NULL
               AND candidate.position > b.approved_through
               AND candidate.position <= b.continuous_through
               AND candidate.observation #>> '{payload,kind}' = 'mutation'
               AND candidate.observation #>> '{payload,change}' = 'write'
               AND (candidate.observation #>> '{payload,native_write,update}' IN ('true', 'false')
                    OR candidate.observation #> '{payload,native_write,previous}' IS NOT NULL)
               AND NOT EXISTS (
                   SELECT FROM check_registrations r
                   WHERE r.approval_id = b.approval_id
                     AND r.source_id = b.source_id AND r.event_id = candidate.event_id
               )
             ORDER BY candidate.position, b.approval_id LIMIT 1 FOR UPDATE OF b",
        )
        .bind(source)
        .bind(event_id)
        .fetch_optional(&mut *tx)
        .await?;
        let Some(waiting) = waiting else {
            return Ok(false);
        };
        let approval = waiting.approval;
        approval.binding.verify_definition()?;
        let selection = Selection {
            check: CheckRef {
                id: approval.approval_id,
                revision: approval.revision.to_string(),
            },
            subject: EventRef {
                source_id: approval.binding.source_id.clone(),
                event_id: waiting.event_id,
            },
            through: approval.journal_through,
            input: None,
        };
        let event = subject(tx, &approval.binding, &selection.subject, selection.through).await?;
        register(tx, actor, &selection, &approval.binding, &event, None).await?;
        Ok(true)
    }
}
