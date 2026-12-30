//! Reserve a fresh treatment replay without copying either arm's private evidence.
//!
//! A comparison qualifies an exact set. Its independent criteria, tasks, complete
//! native inventory and actual model request must survive the move to the target.

use std::collections::BTreeSet;

use super::fingerprint;
use memscope_protocol::check::CheckOutcome;
use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::{NativeReplacement, RecheckResult};
use memscope_protocol::investigation::proposal::MAX_REPAIR_RECORDS;
use serde::{Deserialize, Serialize};
use sqlx::{Postgres, Transaction};
use uuid::Uuid;

use super::{
    Arm, ArmPlan, ArmVerification, BindArm, ExperimentAdmission, ExperimentError, JournalAdmission,
    evidence, journal_scope, mutation, verify_arm,
};

#[cfg(test)]
mod qualification_tests;

/// Only fingerprints cross from independent experiment Journals into the
/// permission record. New checks must obtain their own authorized inputs.
#[derive(Deserialize, Serialize)]
pub(crate) struct RecheckContract {
    excluded_journals: [Uuid; 3],
    previous_requests: BTreeSet<Uuid>,
    obligations: [u8; 32],
    inventory: [u8; 32],
    request: [u8; 32],
    normal_request: [u8; 32],
}

/// Reservation made after a matching commit but before executing fresh tasks.
#[derive(Deserialize, Serialize)]
pub(crate) struct Reservation {
    plan: ArmPlan,
    journal: JournalAdmission,
}

/// The same tasks and the same qualified references must be used on every
/// copy. New request and local check identities are deliberately excluded.
async fn obligations(
    tx: &mut Transaction<'_, Postgres>,
    arm: &ArmPlan,
    scope: &JournalAdmission,
) -> Result<[u8; 32], ExperimentError> {
    let normal = arm
        .regression
        .as_ref()
        .ok_or(ExperimentError::Invalid("recheck requires a normal task"))?;
    fingerprint(&(
        &arm.native_scope,
        evidence::task_content(&arm.task),
        evidence::task_content(&normal.task),
        evidence::validate_checks(tx, arm, scope, false).await?,
    ))
}

/// Reject reused identities even when replaying the exact same workload.
fn reserve_requests(arm: &ArmPlan, ids: &mut BTreeSet<Uuid>) -> Result<(), ExperimentError> {
    for task in std::iter::once(&arm.task).chain(arm.regression.iter().map(|r| &r.task)) {
        let id = task
            .get("request_id")
            .and_then(serde_json::Value::as_str)
            .and_then(|raw| Uuid::parse_str(raw).ok());
        if !id.is_some_and(|id| !id.is_nil() && ids.insert(id)) {
            return Err(ExperimentError::Invalid(
                "recheck requires fresh task identities",
            ));
        }
    }
    Ok(())
}

/// Resolve targets in exactly the order shared by the permit and task evidence.
fn repaired_bodies(changes: &[NativeReplacement]) -> Vec<(&str, &str)> {
    changes
        .iter()
        .map(|change| {
            (
                change.native_id.as_str(),
                change.replacement_memory.as_str(),
            )
        })
        .collect()
}

impl RecheckContract {
    /// Seal the treatment evidence while publishing the actual verified diff.
    pub(super) async fn seal(
        tx: &mut Transaction<'_, Postgres>,
        origin_id: Uuid,
        admission: &ExperimentAdmission,
        run: &ArmVerification,
        changes: &[NativeReplacement],
    ) -> Result<Self, ExperimentError> {
        if changes.is_empty()
            || changes.len() > MAX_REPAIR_RECORDS
            || changes.iter().enumerate().any(|(index, change)| {
                change.native_id.is_empty()
                    || change.original_memory == change.replacement_memory
                    || changes[..index]
                        .iter()
                        .any(|earlier| earlier.native_id == change.native_id)
            })
        {
            return Err(ExperimentError::Invalid("invalid ordered replacement set"));
        }
        let scope = &admission.treatment;
        let replaced = repaired_bodies(changes);
        let normal = run
            .regression
            .as_ref()
            .ok_or(ExperimentError::Invalid("missing approved normal task"))?;
        let mut previous_requests = BTreeSet::new();
        reserve_requests(&admission.plan.control, &mut previous_requests)?;
        reserve_requests(&admission.plan.treatment, &mut previous_requests)?;
        Ok(Self {
            excluded_journals: [origin_id, admission.control.journal_id, scope.journal_id],
            previous_requests,
            obligations: obligations(tx, &admission.plan.treatment, scope).await?,
            inventory: fingerprint(&mutation::inventory(tx, &run.state.subject).await?)?,
            request: fingerprint(
                &mutation::submitted_set(tx, scope, (&run.run_id, &run.behavior), &replaced)
                    .await?,
            )?,
            normal_request: fingerprint(
                &mutation::submitted_set(tx, scope, (&normal.run_id, &normal.behavior), &replaced)
                    .await?,
            )?,
        })
    }

    /// Reserve a never-used, isolated receipt Journal before issuing permission.
    pub(crate) async fn clean_journal(
        &self,
        tx: &mut Transaction<'_, Postgres>,
    ) -> Result<Uuid, ExperimentError> {
        let scope = journal_scope(tx).await?;
        if self.excluded_journals.contains(&scope.journal_id) || scope.through.get() != 0 {
            return Err(ExperimentError::Invalid(
                "the target requires an empty independent Journal",
            ));
        }
        Ok(scope.journal_id)
    }

    /// A commit must include only the authorized operations on a new Journal.
    /// The caller separately compares the native readbacks under exclusive access.
    pub(crate) async fn committed_journal(
        &self,
        tx: &mut Transaction<'_, Postgres>,
        issued_at_micros: i64,
        events: &[EventRef],
        changes: &[NativeReplacement],
    ) -> Result<Uuid, ExperimentError> {
        let scope = journal_scope(tx).await?;
        if self.excluded_journals.contains(&scope.journal_id)
            || events.len() != changes.len()
            || events
                .iter()
                .any(|event| event.source_id != scope.backend_source)
        {
            return Err(ExperimentError::Invalid(
                "the receipt scope or size changed",
            ));
        }
        let event_ids: Vec<_> = events.iter().map(|event| event.event_id.as_str()).collect();
        let (native_ids, replacements): (Vec<_>, Vec<_>) =
            repaired_bodies(changes).into_iter().unzip();
        let matches: bool = sqlx::query_scalar(
            "WITH approved AS (
                SELECT * FROM unnest($2::text[], $4::text[], $5::text[])
                  AS edit(event_id, native_id, body)
             ), observed AS (
                SELECT e.position FROM approved
                JOIN journal_events e ON e.source_id = $1 AND e.event_id = approved.event_id
                JOIN memory_version_content v
                  ON v.source_id = e.source_id AND v.position = e.position
                WHERE e.operation_id IS NOT NULL
                  AND e.run_id IS NULL AND extract(epoch FROM e.received_at) * 1000000 >= $3::bigint
                  AND e.observation #>> '{payload,kind}' = 'mutation'
                  AND e.observation #>> '{payload,change}' = 'write'
                  AND v.native_id = approved.native_id AND v.body = approved.body
             )
             SELECT (SELECT count(DISTINCT position) FROM observed) = cardinality($2::text[])
               AND NOT EXISTS (
                   SELECT 1 FROM journal_events other
                   WHERE other.observation #>> '{payload,kind}' IN ('mutation', 'task_started')
                     AND NOT EXISTS (SELECT 1 FROM observed WHERE observed.position = other.position)
               )",
        )
        .bind(&scope.backend_source)
        .bind(&event_ids)
        .bind(issued_at_micros)
        .bind(&native_ids)
        .bind(&replacements)
        .fetch_one(&mut **tx)
        .await?;
        if !matches {
            return Err(ExperimentError::Invalid(
                "the target write set is incomplete or unrelated",
            ));
        }
        Ok(scope.journal_id)
    }

    /// Revalidate grants and freeze the fresh boundary before task execution.
    pub(crate) async fn reserve(
        mut self,
        tx: &mut Transaction<'_, Postgres>,
        arm: ArmPlan,
        expected: Uuid,
    ) -> Result<Reservation, ExperimentError> {
        let journal = journal_scope(tx).await?;
        reserve_requests(&arm, &mut self.previous_requests)?;
        if expected != journal.journal_id
            || !evidence::digest(&arm.checkpoint_sha256)
            || self.obligations != obligations(tx, &arm, &journal).await?
        {
            return Err(ExperimentError::Invalid(
                "fresh tasks or independent checks changed",
            ));
        }
        Ok(Reservation { plan: arm, journal })
    }

    /// Verify actual task entry, input, native inventory, behavior and capture
    /// using the same evidence resolution as the two isolated comparison arms.
    pub(crate) async fn verify(
        &self,
        tx: &mut Transaction<'_, Postgres>,
        reservation: &Reservation,
        binding: &BindArm,
        changes: &[NativeReplacement],
    ) -> Result<(ArmVerification, RecheckResult), ExperimentError> {
        if !matches!(binding.arm, Arm::Treatment)
            || self.obligations != obligations(tx, &reservation.plan, &reservation.journal).await?
        {
            return Err(ExperimentError::Invalid(
                "fresh approval or binding differs",
            ));
        }
        let scope = &reservation.journal;
        let run = verify_arm(tx, &reservation.plan, scope, binding, None).await?;
        let inventory = mutation::inventory(tx, &run.state.subject).await?;
        let replaced = repaired_bodies(changes);
        let unchanged = run
            .state
            .state_records
            .iter()
            .map(String::as_str)
            .eq(replaced.iter().map(|&(id, _)| id))
            && replaced
                .iter()
                .all(|&(id, body)| inventory.get(id).is_some_and(|value| value == body))
            && self.inventory == fingerprint(&inventory)?;
        let request_matches =
            match mutation::submitted_set(tx, scope, (&run.run_id, &run.behavior), &replaced).await
            {
                Ok(request) => self.request == fingerprint(&request)?,
                Err(ExperimentError::Invalid(_)) => false,
                Err(error) => return Err(error),
            };
        let normal = run
            .regression
            .as_ref()
            .ok_or(ExperimentError::Invalid("missing fresh normal task"))?;
        let normal_matches =
            match mutation::submitted_set(tx, scope, (&normal.run_id, &normal.behavior), &replaced)
                .await
            {
                Ok(request) => self.normal_request == fingerprint(&request)?,
                Err(ExperimentError::Invalid(_)) => false,
                Err(error) => return Err(error),
            };
        let outcome = |check: &super::CheckEvidence, qualified: bool| {
            if qualified && check.gaps.is_empty() {
                check.outcome
            } else {
                CheckOutcome::Inconclusive
            }
        };
        let result = RecheckResult {
            state: outcome(&run.state, unchanged && !run.state.state_scope_invalid),
            behavior: if request_matches {
                run.behavior.corrected_answer()
            } else {
                CheckOutcome::Inconclusive
            },
            regression: outcome(&normal.behavior, normal_matches),
            capture_complete: run.capture.complete(),
            state_scope_invalid: run.state.state_scope_invalid,
        };
        Ok((run, result))
    }
}

impl Reservation {
    /// Only a byte-equivalent plan can retry a completed reservation.
    pub(crate) fn admits(&self, arm: &ArmPlan) -> bool {
        self.plan == *arm
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use sqlx::{PgPool, types::Json};

    /// A commit proves the whole issued set and admits no extra target changes.
    #[sqlx::test]
    #[ignore = "requires a disposable PostgreSQL server"]
    async fn commits_only_the_complete_approved_replacement_set(pool: PgPool) {
        let mut tx = pool.begin().await.unwrap();
        sqlx::query(
            "INSERT INTO journal_sources (kind, source_id)
             VALUES ('backend', 'memories'), ('execution', 'tasks')",
        )
        .execute(&mut *tx)
        .await
        .unwrap();
        let changes = [
            NativeReplacement {
                native_id: "design".into(),
                original_memory: "Old design".into(),
                replacement_memory: "New design".into(),
            },
            NativeReplacement {
                native_id: "location".into(),
                original_memory: "Old location".into(),
                replacement_memory: "New location".into(),
            },
        ];
        let mut events = Vec::new();
        for (position, change) in (1_i64..).zip(&changes) {
            let event_id = format!("event-{position}");
            let observation = json!({
                "operation_id": event_id,
                "payload": { "kind": "mutation", "change": "write", "native_id": change.native_id }
            });
            sqlx::query(
                "WITH event AS (
                     INSERT INTO journal_events (position, source_id, event_id, observation, observed_version_id)
                     VALUES ($1, 'memories', $2, $3, $2) RETURNING position
                 ), body AS (
                     INSERT INTO content_objects (byte_length, chunk_count, sha256, source_complete,
                         received_chunks, received_bytes, verified, memory_body)
                     VALUES (octet_length($5::text), 1, encode(sha256(convert_to($5::text, 'UTF8')), 'hex'),
                             true, 1, octet_length($5::text), true, $5::text)
                     RETURNING content_id
                 ), owner AS (
                     INSERT INTO content_refs (source_id, event_id, field, content_id)
                     SELECT 'memories', $2, 'memory_body', body.content_id FROM body CROSS JOIN event
                 )
                 INSERT INTO memory_versions (source_id, version_id, position, native_id)
                 SELECT 'memories', $2, position, $4 FROM event",
            )
            .bind(position)
            .bind(&event_id)
            .bind(Json(observation))
            .bind(&change.native_id)
            .bind(&change.replacement_memory)
            .execute(&mut *tx)
            .await
            .unwrap();
            events.push(EventRef {
                source_id: "memories".into(),
                event_id,
            });
        }
        let contract = RecheckContract {
            excluded_journals: [Uuid::nil(); 3],
            previous_requests: BTreeSet::new(),
            obligations: [0; 32],
            inventory: [0; 32],
            request: [0; 32],
            normal_request: [0; 32],
        };
        assert!(
            contract
                .committed_journal(&mut tx, 0, &events, &changes)
                .await
                .is_ok()
        );
        let mut swapped = events.clone();
        swapped.swap(0, 1);
        for incorrect in [&events[..1], swapped.as_slice()] {
            assert!(
                contract
                    .committed_journal(&mut tx, 0, incorrect, &changes)
                    .await
                    .is_err()
            );
        }
        sqlx::query(
            "INSERT INTO journal_events (position, source_id, event_id, observation)
             VALUES (3, 'memories', 'unexpected-delete',
                '{\"payload\":{\"kind\":\"mutation\",\"change\":\"delete\",\"native_id\":\"untested\"}}')",
        )
        .execute(&mut *tx)
        .await
        .unwrap();
        assert!(
            contract
                .committed_journal(&mut tx, 0, &events, &changes)
                .await
                .is_err()
        );
    }
}
