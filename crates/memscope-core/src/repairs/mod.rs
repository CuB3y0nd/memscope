//! Authorize one verified repair on a quiescent test instance.
//!
//! The MVP admits a dedicated, stopped restore from a verified baseline.
//! This grant cannot turn an observed production deployment into a writable
//! target. The native executor checks exclusion again before any mutation.

mod application;
mod decision;
mod recheck;

pub use application::{ApplicationReceipt, RepairPermit, authorize_promotion, claim, record};
pub use recheck::{PrepareRecheck, RecheckRequest, interrupt_recheck, prepare_recheck, recheck};

use memscope_protocol::experiment::ExperimentRef;
use memscope_protocol::experiment::RepairApproval;
use memscope_protocol::finding::FindingRef;
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use crate::experiments::{ExperimentError, current_finding};
use crate::findings::parse_revision;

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
    /// The owner prepared an instance whose complete staged state can be promoted.
    pub staged: bool,
}

/// Lock the independently confirmed revisions that authorize this exact set.
/// Lock them in Journal order before acquiring a target or approval lock.
async fn require_current_candidate(
    tx: &mut PgConnection,
    experiment: Uuid,
    revision: i64,
) -> Result<(), ExperimentError> {
    let (id, anchor, Json(related)): (String, i64, Json<Vec<FindingRef>>) = sqlx::query_as(
        "SELECT f.finding_id, f.revision, c.related_findings
         FROM finding_experiments e
         JOIN finding_revisions f ON f.revision = e.finding_revision
         JOIN repair_candidates c ON c.comparison_revision = e.revision
         WHERE e.experiment_id = $1 AND e.revision = $2 AND e.withdrawn_at IS NULL",
    )
    .bind(experiment)
    .bind(revision)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::NotFound)?;
    let mut findings = vec![(anchor, id)];
    for finding in related {
        findings.push((parse_revision(&finding.revision)?, finding.id));
    }
    findings.sort_unstable();
    findings.dedup();
    for (version, finding) in findings {
        current_finding(tx, &finding, version).await?;
    }
    Ok(())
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
    if !target.staged {
        return Err(ExperimentError::Invalid(
            "the target requires staged promotion",
        ));
    }
    let revision = parse_revision(&comparison.revision)?;
    let pool = owner(origin).await?;
    let mut tx = pool.begin().await?;
    require_current_candidate(&mut tx, comparison.id, revision).await?;
    sqlx::query(
        "SELECT 1 FROM repair_candidates c
             JOIN finding_experiments e ON e.revision = c.comparison_revision
             WHERE c.baseline_sha256 = $1 AND c.native_scope = $2
               AND e.experiment_id = $3 AND e.revision = $4
               AND e.report ? 'recovery' AND e.withdrawn_at IS NULL
             FOR SHARE OF e",
    )
    .bind(&target.baseline_sha256)
    .bind(&target.native_scope)
    .bind(comparison.id)
    .bind(revision)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::Invalid(
        "the target baseline, scope or staged commit is not qualified",
    ))?;
    sqlx::query(
        "INSERT INTO repair_targets (target_id, label, baseline_sha256, native_scope, comparison_revision, staged)
         VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT DO NOTHING",
    )
    .bind(target.target_id)
    .bind(&target.label)
    .bind(&target.baseline_sha256)
    .bind(&target.native_scope)
    .bind(revision)
    .bind(target.staged)
    .execute(&mut *tx)
    .await?;
    let stored: RepairTarget = sqlx::query_as(
        "SELECT target_id, label, baseline_sha256, native_scope, staged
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
