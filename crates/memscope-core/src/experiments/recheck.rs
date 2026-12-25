//! Reserve a fresh treatment replay without copying either arm's private evidence.
//!
//! A comparison qualifies a single edit. Its independent criteria, tasks, complete
//! native inventory and actual model request must survive the move to the target.

use std::collections::BTreeSet;

use super::fingerprint;
use memscope_protocol::check::CheckOutcome;
use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::RecheckResult;
use serde::{Deserialize, Serialize};
use sqlx::{Postgres, Transaction};
use uuid::Uuid;

use super::{
    Arm, ArmPlan, ArmVerification, BindArm, ExperimentAdmission, ExperimentError, JournalAdmission,
    evidence, journal_scope, mutation, verify_arm,
};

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

impl RecheckContract {
    /// Seal the treatment evidence while publishing the actual verified diff.
    pub(super) async fn seal(
        tx: &mut Transaction<'_, Postgres>,
        origin_id: Uuid,
        admission: &ExperimentAdmission,
        run: &ArmVerification,
        native_id: &str,
        replacement: &str,
    ) -> Result<Self, ExperimentError> {
        let scope = &admission.treatment;
        let mut previous_requests = BTreeSet::new();
        reserve_requests(&admission.plan.control, &mut previous_requests)?;
        reserve_requests(&admission.plan.treatment, &mut previous_requests)?;
        Ok(Self {
            excluded_journals: [origin_id, admission.control.journal_id, scope.journal_id],
            previous_requests,
            obligations: obligations(tx, &admission.plan.treatment, scope).await?,
            inventory: fingerprint(&mutation::inventory(tx, &run.state.subject).await?)?,
            request: fingerprint(
                &mutation::submitted(
                    tx,
                    scope,
                    (&run.run_id, &run.behavior),
                    native_id,
                    replacement,
                )
                .await?,
            )?,
            normal_request: fingerprint(
                &mutation::protected_request(tx, scope, run, native_id, replacement).await?,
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

    /// A commit must come from the only authorized operation on a new Journal.
    /// The caller separately compares the native readbacks under exclusive access.
    pub(crate) async fn committed_journal(
        &self,
        tx: &mut Transaction<'_, Postgres>,
        issued_at_micros: i64,
        event: &EventRef,
        native_id: &str,
        replacement: &str,
    ) -> Result<Uuid, ExperimentError> {
        let scope = journal_scope(tx).await?;
        let matches: bool = sqlx::query_scalar(
            "SELECT EXISTS (
                SELECT 1 FROM journal_events e JOIN memory_version_content v
                  ON v.source_id = e.source_id AND v.position = e.position
                WHERE e.source_id = $1 AND e.event_id = $2 AND e.operation_id IS NOT NULL
                  AND e.run_id IS NULL AND extract(epoch FROM e.received_at) * 1000000 >= $3::bigint
                  AND e.observation #>> '{payload,kind}' = 'mutation'
                  AND e.observation #>> '{payload,change}' = 'write'
                  AND v.native_id = $4 AND v.body = $5
                  AND NOT EXISTS (
                      SELECT 1 FROM journal_events other WHERE other.position <> e.position
                      AND other.observation #>> '{payload,kind}' IN ('mutation', 'task_started')
                  )
            )",
        )
        .bind(&event.source_id)
        .bind(&event.event_id)
        .bind(issued_at_micros)
        .bind(native_id)
        .bind(replacement)
        .fetch_one(&mut **tx)
        .await?;
        if self.excluded_journals.contains(&scope.journal_id)
            || event.source_id != scope.backend_source
            || !matches
        {
            return Err(ExperimentError::Invalid(
                "the target write is missing or unrelated",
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
        native_id: &str,
        replacement: &str,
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
        let unchanged = inventory
            .get(native_id)
            .is_some_and(|body| body == replacement)
            && self.inventory == fingerprint(&inventory)?;
        let request_matches = match mutation::submitted(
            tx,
            scope,
            (&run.run_id, &run.behavior),
            native_id,
            replacement,
        )
        .await
        {
            Ok(request) => self.request == fingerprint(&request)?,
            Err(ExperimentError::Invalid(_)) => false,
            Err(error) => return Err(error),
        };
        let normal_matches =
            match mutation::protected_request(tx, scope, &run, native_id, replacement).await {
                Ok(request) => self.normal_request == fingerprint(&request)?,
                Err(ExperimentError::Invalid(_)) => false,
                Err(error) => return Err(error),
            };
        let normal = run
            .regression
            .as_ref()
            .ok_or(ExperimentError::Invalid("missing fresh normal task"))?;
        let outcome = |check: &super::CheckEvidence, qualified: bool| {
            if qualified && check.gaps.is_empty() {
                check.outcome
            } else {
                CheckOutcome::Inconclusive
            }
        };
        let result = RecheckResult {
            state: outcome(&run.state, unchanged),
            behavior: outcome(&run.behavior, request_matches),
            regression: outcome(&normal.behavior, normal_matches),
            capture_complete: run.capture.complete(),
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
