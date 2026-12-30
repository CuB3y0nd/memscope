//! Local owner administration for paired development experiments.

pub(crate) mod attempts;
mod delivery;
mod evidence;
mod mutation;
mod publication;
pub(crate) mod recheck;
mod recovery;
mod review_sources;
mod trial;
mod types;
pub use attempts::{LocalExecutionStop, stop_execution};
pub(crate) use review_sources::original_for_write;
pub use review_sources::{AnswerSource, RepairSources, repair_sources};
pub use trial::{
    TaskReview, TaskReviewDecision, TaskReviewReceipt, interrupt, related_repair_sources,
};

pub use delivery::{
    AttemptCompletion, CaptureEnd, CaptureEndGap, CaptureReportIssue, ProducerEnding, SourceEnding,
};
pub use memscope_protocol::experiment::{BehaviorGoal, VerificationOutcome};
pub(crate) use publication::origin::current_finding;
pub use types::{
    Arm, ArmPlan, ArmVerification, BindArm, CheckEvidence, CheckPlan, ExperimentAdmission,
    ExperimentPlan, ExperimentScope, ExperimentVerification, JournalAdmission, RegressionEvidence,
    RegressionPlan, recovery_stops, verdict,
};

use memscope_protocol::evidence::JournalPosition;
use serde::Serialize;
use sha2::{Digest, Sha256};
use sqlx::postgres::PgPoolOptions;
use sqlx::types::Json;
use sqlx::{PgConnection, PgPool, Postgres, Transaction};
use thiserror::Error;
use uuid::Uuid;

/// Canonical maps and ordered evidence lists preserve repeated observations.
fn fingerprint(value: &impl Serialize) -> Result<[u8; 32], ExperimentError> {
    Ok(Sha256::digest(serde_json::to_vec(value)?).into())
}

/// An unsuccessful local experiment operation.
#[derive(Debug, Error)]
pub enum ExperimentError {
    /// The frozen inputs or scoped evidence do not meet admission.
    #[error("experiment evidence or approval does not match: {0}")]
    Invalid(&'static str),
    /// The normal tasks did not furnish equivalent evidence of memory use.
    #[error("the normal task lacks comparable use of the reviewed record")]
    NormalUseUnverified,
    /// No experiment exists in the authorized Journal.
    #[error("experiment is unavailable")]
    NotFound,
    /// An immutable approval or result already has different contents.
    #[error("the experiment already has a different retained approval or binding")]
    Conflict,
    /// Managed Journal unavailable.
    #[error("experiment storage failed")]
    Storage(#[from] sqlx::Error),
    /// Invalid stored evidence.
    #[error("experiment evidence could not be decoded")]
    Evidence(#[from] serde_json::Error),
    /// Core could not resolve the authorized independent reference.
    #[error("experiment reference evidence is unavailable")]
    Reference(#[from] crate::checks::CheckError),
    /// Capture coverage could not be reconciled in the authorized Journal.
    #[error("experiment capture reconciliation failed")]
    Capture(#[from] crate::Error),
}

/// Owner connections for an experiment spanning separate observation Journals.
pub struct ExperimentAdministration {
    control: PgPool,
    treatment: PgPool,
}

impl ExperimentAdministration {
    /// Open the two initialized Journals using their local owner credentials.
    ///
    /// # Errors
    /// Reports an unavailable Journal.
    pub async fn connect(control: &str, treatment: &str) -> Result<Self, ExperimentError> {
        Ok(Self {
            control: PgPoolOptions::new()
                .max_connections(2)
                .connect(control)
                .await?,
            treatment: PgPoolOptions::new()
                .max_connections(2)
                .connect(treatment)
                .await?,
        })
    }

    /// Read an admitted experiment and its retained verification.
    ///
    /// # Errors
    /// Requires access to the control Journal and an existing experiment.
    pub async fn read(control: &str, id: Uuid) -> Result<ExperimentVerification, ExperimentError> {
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(control)
            .await?;
        let mut tx = pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        let report = verification(&mut tx, id).await?;
        tx.commit().await?;
        Ok(report)
    }

    /// Freeze the held plan and both Journal cutoffs before dispatch.
    /// # Errors
    /// Rejects wrong or public checks, unqualified inputs, the same Journal in
    /// both arms, and reuse of an identity with different approval.
    pub async fn admit(
        &self,
        plan: ExperimentPlan,
    ) -> Result<ExperimentAdmission, ExperimentError> {
        self.admit_in_scope(plan, ExperimentScope::Held, None).await
    }

    /// Freeze the comparison under the explicitly selected authority.
    async fn admit_in_scope(
        &self,
        plan: ExperimentPlan,
        scope: ExperimentScope,
        review: Option<(&mut PgConnection, i64, Option<&str>, &mutation::OriginWrite)>,
    ) -> Result<ExperimentAdmission, ExperimentError> {
        evidence::validate_plan(&plan)?;
        let mut control = self.control.begin().await?;
        let mut treatment = self.treatment.begin().await?;
        let control_scope = journal_scope(&mut control).await?;
        let treatment_scope = journal_scope(&mut treatment).await?;
        if control_scope.journal_id == treatment_scope.journal_id {
            return Err(ExperimentError::Invalid(
                "the arms require independent Journals",
            ));
        }
        if let ExperimentScope::Finding { journal_id, .. } = &scope
            && [control_scope.journal_id, treatment_scope.journal_id].contains(journal_id)
        {
            return Err(ExperimentError::Invalid(
                "the origin must be separate from both experiment arms",
            ));
        }
        let held = matches!(scope, ExperimentScope::Held);
        let definitions =
            evidence::validate_checks(&mut control, &plan.control, &control_scope, held).await?;
        if definitions
            != evidence::validate_checks(&mut treatment, &plan.treatment, &treatment_scope, held)
                .await?
        {
            return Err(ExperimentError::Invalid(
                "the arms must use equivalent approved checks and inputs",
            ));
        }
        let id = plan.id;
        let proposed = ExperimentAdmission {
            plan,
            control: control_scope,
            treatment: treatment_scope,
            scope,
        };
        sqlx::query(
            "INSERT INTO experiments (experiment_id, approval, approved_by)
             VALUES ($1, $2, current_user) ON CONFLICT DO NOTHING",
        )
        .bind(id)
        .bind(Json(&proposed))
        .execute(&mut *control)
        .await?;
        let retained = admission(&mut control, id).await?;
        if retained.plan != proposed.plan
            || retained.scope != proposed.scope
            || !same_scope(&retained.control, &proposed.control)
            || !same_scope(&retained.treatment, &proposed.treatment)
        {
            return Err(ExperimentError::Conflict);
        }
        if let Some((origin, revision, pointer, original)) = review {
            trial::bind_review(
                origin,
                &mut control,
                revision,
                &retained,
                &definitions,
                pointer,
                original,
            )
            .await?;
        }
        control.commit().await?;
        treatment.commit().await?;
        Ok(retained)
    }
    /// Bind one admitted arm to every required evaluated check atomically.
    ///
    /// # Errors
    /// Rejects wrong scope, event, cutoff, approval, or independent input.
    /// An earlier arm binding accepts only an exact retry.
    pub async fn bind(
        &self,
        id: Uuid,
        binding: BindArm,
    ) -> Result<ArmVerification, ExperimentError> {
        let mut control = self.control.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            .execute(&mut *control)
            .await?;
        let approved = admission(&mut control, id).await?;
        let (plan, expected) = binding.arm.select(&approved);
        let retained = sqlx::query_scalar::<_, Json<ArmVerification>>(
            "SELECT verification FROM experiment_arms WHERE experiment_id = $1 AND arm = $2",
        )
        .bind(id)
        .bind(binding.arm.key())
        .fetch_optional(&mut *control)
        .await?
        .map(|saved| saved.0);
        let needs_insert = retained.is_none();
        let verified = match binding.arm {
            Arm::Control => verify_arm(&mut control, plan, expected, &binding, retained).await?,
            Arm::Treatment => {
                let mut treatment = self.treatment.begin().await?;
                sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    .execute(&mut *treatment)
                    .await?;
                let verified =
                    verify_arm(&mut treatment, plan, expected, &binding, retained).await?;
                treatment.commit().await?;
                verified
            }
        };
        if !needs_insert {
            control.commit().await?;
            return Ok(verified);
        }
        let inserted = sqlx::query(
            "INSERT INTO experiment_arms (experiment_id, arm, verification)
             VALUES ($1, $2, $3) ON CONFLICT DO NOTHING",
        )
        .bind(id)
        .bind(binding.arm.key())
        .bind(Json(&verified))
        .execute(&mut *control)
        .await?;
        if inserted.rows_affected() != 1 {
            return Err(ExperimentError::Conflict);
        }
        control.commit().await?;
        Ok(verified)
    }
}

/// Read the immutable plan and both sets of already bound results at one cutoff.
async fn verification(
    tx: &mut Transaction<'_, Postgres>,
    id: Uuid,
) -> Result<ExperimentVerification, ExperimentError> {
    let admission = admission(tx, id).await?;
    let rows = sqlx::query_as::<_, (String, Json<ArmVerification>)>(
        "SELECT arm, verification FROM experiment_arms WHERE experiment_id = $1",
    )
    .bind(id)
    .fetch_all(&mut **tx)
    .await?;
    let mut control = None;
    let mut treatment = None;
    for (arm, Json(value)) in rows {
        match arm.as_str() {
            "control" => control = Some(value),
            "treatment" => treatment = Some(value),
            _ => return Err(ExperimentError::Invalid("unknown retained arm")),
        }
    }
    Ok(ExperimentVerification {
        outcome: verdict(
            admission.plan.behavior_goal,
            control.as_ref(),
            treatment.as_ref(),
        ),
        admission,
        control,
        treatment,
    })
}

async fn admission(
    tx: &mut Transaction<'_, Postgres>,
    id: Uuid,
) -> Result<ExperimentAdmission, ExperimentError> {
    let Json(plan) =
        sqlx::query_scalar("SELECT approval FROM experiments WHERE experiment_id = $1")
            .bind(id)
            .fetch_optional(&mut **tx)
            .await?
            .ok_or(ExperimentError::NotFound)?;
    Ok(plan)
}

async fn journal_scope(
    tx: &mut Transaction<'_, Postgres>,
) -> Result<JournalAdmission, ExperimentError> {
    let (journal_id, position, backend_source, execution_source) =
        sqlx::query_as::<_, (Uuid, i64, String, String)>(
            "SELECT c.identity, c.position, b.source_id, e.source_id
             FROM journal_cursor c
             JOIN journal_sources b ON b.kind = 'backend'
             JOIN journal_sources e ON e.kind = 'execution'
             WHERE c.singleton",
        )
        .fetch_one(&mut **tx)
        .await?;
    Ok(JournalAdmission {
        journal_id,
        through: JournalPosition::try_from(position.to_string())
            .map_err(|_| ExperimentError::Invalid("invalid Journal boundary"))?,
        backend_source,
        execution_source,
    })
}

fn same_scope(left: &JournalAdmission, right: &JournalAdmission) -> bool {
    left.journal_id == right.journal_id
        && left.backend_source == right.backend_source
        && left.execution_source == right.execution_source
}

async fn verify_arm(
    tx: &mut Transaction<'_, Postgres>,
    plan: &ArmPlan,
    expected: &JournalAdmission,
    binding: &BindArm,
    retained: Option<ArmVerification>,
) -> Result<ArmVerification, ExperimentError> {
    let observed = journal_scope(tx).await?;
    if !same_scope(expected, &observed) {
        return Err(ExperimentError::Invalid(
            "the connected Journal is not the admitted arm",
        ));
    }
    if let Some(retained) = retained {
        if retained.matches_binding(binding)? {
            return Ok(retained);
        }
        return Err(ExperimentError::Conflict);
    }
    evidence::bind(tx, plan, expected, observed.through, binding).await
}
