//! Authorize one verified change on a quiescent test instance.
//!
//! The MVP admits a dedicated, stopped restore from a verified baseline.
//! This grant cannot turn an observed production deployment into a writable
//! target. The native executor checks exclusion again before any mutation.

mod application;
mod decision;
mod recheck;

pub use application::{ApplicationReceipt, RepairPermit, claim, record};
pub use recheck::{PrepareRecheck, RecheckRequest, interrupt_recheck, prepare_recheck, recheck};

use memscope_protocol::experiment::ExperimentRef;
use memscope_protocol::experiment::RepairApproval;
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use crate::experiments::{ExperimentError, current_finding};

/// Keep administrative operations separate from ordinary Workbench grants.
async fn owner(database: &str) -> Result<sqlx::PgPool, ExperimentError> {
    Ok(PgPoolOptions::new()
        .max_connections(1)
        .connect(database)
        .await?)
}

/// The owner attests that this dedicated target is stopped and restored from
/// the identified native baseline. An eventual executor must recheck that.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize, sqlx::FromRow)]
#[serde(deny_unknown_fields)]
pub struct RepairTarget {
    /// Stable registration identity of the dedicated repair target.
    pub target_id: Uuid,
    /// Non-sensitive display name for reviewing this specific target.
    pub label: String,
    /// Digest of the verified cold manifest used for the restore.
    pub baseline_sha256: String,
    /// Exact native scope in the restored deployment.
    pub native_scope: String,
}

/// Register a stopped target prepared from a verified, published baseline.
/// An exact retry is safe. No credentials or native endpoints are stored.
///
/// # Errors
/// Rejects an invalid label, an unqualified baseline or conflicting identity.
pub async fn register_target(
    origin: &str,
    comparison: ExperimentRef,
    target: RepairTarget,
) -> Result<RepairTarget, ExperimentError> {
    if target.target_id.is_nil() || target.label.trim().is_empty() || target.label.len() > 128 {
        return Err(ExperimentError::Invalid("invalid target identity or label"));
    }
    let revision = crate::findings::parse_revision(&comparison.revision)?;
    let pool = owner(origin).await?;
    let mut tx = pool.begin().await?;
    let qualified: bool = sqlx::query_scalar(
        "SELECT EXISTS (
             SELECT 1 FROM repair_candidates c
             JOIN finding_experiments e ON e.revision = c.comparison_revision
             JOIN public_finding_revisions f ON f.revision = e.finding_revision
             WHERE c.baseline_sha256 = $1 AND c.native_scope = $2
               AND e.experiment_id = $3 AND e.revision = $4
               AND e.report ? 'recovery' AND e.withdrawn_at IS NULL AND f.current
         )",
    )
    .bind(&target.baseline_sha256)
    .bind(&target.native_scope)
    .bind(comparison.id)
    .bind(revision)
    .fetch_one(&mut *tx)
    .await?;
    if !qualified {
        return Err(ExperimentError::Invalid(
            "the target baseline and scope are not qualified",
        ));
    }
    sqlx::query(
        "INSERT INTO repair_targets (target_id, label, baseline_sha256, native_scope, comparison_revision)
         VALUES ($1, $2, $3, $4, $5) ON CONFLICT DO NOTHING",
    )
    .bind(target.target_id)
    .bind(&target.label)
    .bind(&target.baseline_sha256)
    .bind(&target.native_scope)
    .bind(revision)
    .execute(&mut *tx)
    .await?;
    let stored: RepairTarget = sqlx::query_as(
        "SELECT target_id, label, baseline_sha256, native_scope
         FROM repair_targets WHERE target_id = $1 AND comparison_revision = $2",
    )
    .bind(target.target_id)
    .bind(revision)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::Conflict)?;
    if target != stored {
        return Err(ExperimentError::Conflict);
    }
    tx.commit().await?;
    Ok(stored)
}

/// Read the approval just written without exposing its authority or native scope.
async fn read_approval(
    tx: &mut PgConnection,
    revision: i64,
) -> Result<RepairApproval, ExperimentError> {
    let Json(approval) = sqlx::query_scalar(
        "SELECT repair_approval(e.revision, true)
         FROM finding_experiments e WHERE e.revision = $1",
    )
    .bind(revision)
    .fetch_one(tx)
    .await?;
    Ok(approval)
}
