//! Match a fresh post-commit replay to the obligations sealed at publication.

use memscope_protocol::experiment::{RecheckResult, RepairApproval};
use serde::Deserialize;
use sqlx::types::Json;
use uuid::Uuid;

use super::application::{Application, target_snapshot};
use super::{ExperimentError, owner, read_approval};
use crate::experiments::recheck::Reservation;
use crate::experiments::{Arm, ArmPlan, ArmVerification, BindArm};

/// Owner-approved reservation of fresh task inputs and new check identities.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrepareRecheck {
    application_id: Uuid,
    arm: ArmPlan,
}

/// Final binding of every required decision to the fresh observations.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecheckRequest {
    application_id: Uuid,
    binding: BindArm,
}

/// Freeze the prospective state, affected task and normal regression. The
/// original and treatment Journals are never reused as the post-commit run.
///
/// # Errors
/// Requires a matching committed operation, unchanged independent obligations
/// and a previously unused set of task identities.
pub async fn prepare_recheck(
    origin: &str,
    recheck_url: &str,
    request: PrepareRecheck,
) -> Result<RepairApproval, ExperimentError> {
    let pool = owner(origin).await?;
    let mut tx = pool.begin().await?;
    let app = Application::load(&mut tx, request.application_id).await?;
    if !app.committed() {
        return Err(ExperimentError::Invalid(
            "the target has no verified commit",
        ));
    }
    let previous: Option<Json<Reservation>> =
        sqlx::query_scalar("SELECT reservation FROM repair_applications WHERE application_id = $1 AND NOT recheck_interrupted")
            .bind(request.application_id)
            .fetch_one(&mut *tx)
            .await?;
    if let Some(prior) = previous {
        if !prior.admits(&request.arm) {
            return Err(ExperimentError::Conflict);
        }
    } else {
        let fresh = owner(recheck_url).await?;
        let mut snapshot = target_snapshot(&fresh).await?;
        let reservation = app
            .contract
            .0
            .reserve(&mut snapshot, request.arm, app.target_journal)
            .await?;
        snapshot.commit().await?;
        sqlx::query("UPDATE repair_applications SET reservation = $2 WHERE application_id = $1")
            .bind(request.application_id)
            .bind(Json(reservation))
            .execute(&mut *tx)
            .await?;
    }
    let status = read_approval(&mut tx, app.comparison_revision).await?;
    tx.commit().await?;
    Ok(status)
}

/// Resolve new decisions only after all admitted tasks have run. The owner
/// can retry a lost reply but cannot change evidence after seeing the result.
///
/// # Errors
/// Rejects an arbitrary task, unrelated Journal, changed check approval,
/// missing pre-dispatch reservation and conflicting second bindings.
pub async fn recheck(
    origin: &str,
    recheck_url: &str,
    request: RecheckRequest,
) -> Result<RepairApproval, ExperimentError> {
    let pool = owner(origin).await?;
    let mut tx = pool.begin().await?;
    let app = Application::load(&mut tx, request.application_id).await?;
    let (Json(reservation), previous): (Json<Reservation>, Option<Json<ArmVerification>>) =
        sqlx::query_as(
            "SELECT reservation, verification FROM repair_applications
             WHERE application_id = $1 AND reservation IS NOT NULL AND NOT recheck_interrupted",
        )
        .bind(request.application_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(ExperimentError::Invalid("no committed recheck reservation"))?;
    if let Some(previous) = previous {
        if !matches!(request.binding.arm, Arm::Treatment)
            || !previous.matches_binding(&request.binding)?
        {
            return Err(ExperimentError::Conflict);
        }
    } else {
        let fresh = owner(recheck_url).await?;
        let mut snapshot = target_snapshot(&fresh).await?;
        let (verification, result): (_, RecheckResult) = app
            .contract
            .verify(
                &mut snapshot,
                &reservation,
                &request.binding,
                &app.native_id,
                &app.replacement,
            )
            .await?;
        snapshot.commit().await?;
        sqlx::query(
            "UPDATE repair_applications SET verification = $2, result = $3 WHERE application_id = $1",
        )
        .bind(request.application_id)
        .bind(Json(verification))
        .bind(Json(result))
        .execute(&mut *tx)
        .await?;
    }
    let status = read_approval(&mut tx, app.comparison_revision).await?;
    tx.commit().await?;
    Ok(status)
}

/// Mark a stopped post-commit run without replacing a settled recheck or
/// reopening permission to write. The only confirmed effect is the commit.
///
/// # Errors
/// Rejects unknown or uncommitted applications.
pub async fn interrupt_recheck(origin: &str, application: Uuid) -> Result<(), ExperimentError> {
    let pool = owner(origin).await?;
    let result = sqlx::query(
        "UPDATE repair_applications SET recheck_interrupted = true
         WHERE application_id = $1 AND receipt->>'commit' = 'committed'
           AND result IS NULL",
    )
    .bind(application)
    .execute(&pool)
    .await?;
    if result.rows_affected() == 0 {
        return Err(ExperimentError::NotFound);
    }
    Ok(())
}
