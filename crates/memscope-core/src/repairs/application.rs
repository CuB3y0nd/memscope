//! Issue a single native edit to the owner of a stopped target.
//!
//! Issuance and dispatch are distinct. Losing a reply leaves the application
//! unresolved, never eligible for another blind attempt.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::RepairApproval;
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, PgPool, Postgres, Transaction, types::Json};
use uuid::Uuid;

use super::{ExperimentError, current_finding, owner, read_approval};
use crate::experiments::recheck::RecheckContract;

/// The exact, owner-only work item. Preflight must match every native
/// precondition under exclusive access before consuming the authorization.
#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct RepairPermit {
    /// Single-use operation tracked in the origin Journal.
    pub application_id: Uuid,
    /// Only the registered deployment with this identity may be changed.
    pub target_id: Uuid,
    /// Verified stopped native baseline.
    pub baseline_sha256: String,
    /// Approved plan and its evidence.
    pub comparison_sha256: String,
    /// Frozen Target image for the recheck.
    pub image_sha256: String,
    /// Native collection in the dedicated target.
    pub native_scope: String,
    /// The only native record eligible for replacement.
    pub native_id: String,
    /// Additional precondition alongside the full native-state digest.
    pub original_memory: String,
    /// Exactly the replacement that passed the isolated trial.
    pub replacement_memory: String,
    /// Reject a repair that cannot start before this UTC Unix second.
    pub expires_at_seconds: i64,
}

/// Outcome of the native operation before running any validation tasks.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
enum Commit {
    Committed,
    Rejected,
    Unknown,
    Partial,
}

/// Receipt from the independent executor, including verified native state
/// digests and an ordinary SDK event for a successful write.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApplicationReceipt {
    application_id: Uuid,
    commit: Commit,
    before_points_sha256: Option<String>,
    after_points_sha256: Option<String>,
    mutation_event: Option<EventRef>,
}

impl ApplicationReceipt {
    /// An empty digest or an unobserved replacement cannot prove a commit.
    fn validate(&self) -> Result<Option<&EventRef>, ExperimentError> {
        for digest in [&self.before_points_sha256, &self.after_points_sha256]
            .into_iter()
            .flatten()
        {
            if digest.len() != 64
                || !digest
                    .bytes()
                    .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
            {
                return Err(ExperimentError::Invalid("invalid native readback digest"));
            }
        }
        match (&self.commit, &self.mutation_event) {
            (Commit::Committed, Some(event))
                if self.before_points_sha256.is_some()
                    && self.after_points_sha256.is_some()
                    && self.before_points_sha256 != self.after_points_sha256 =>
            {
                Ok(Some(event))
            }
            (Commit::Committed, _) | (Commit::Rejected, Some(_)) => Err(ExperimentError::Invalid(
                "native result and commit evidence disagree",
            )),
            _ => Ok(None),
        }
    }
}

/// Reuse the same lock order as publication and owner approval.
async fn lock_candidate(
    tx: &mut Transaction<'_, Postgres>,
    experiment: Uuid,
    revision: i64,
    target: Uuid,
) -> Result<RecheckContract, ExperimentError> {
    let (finding, version, Json(contract)): (String, i64, Json<RecheckContract>) = sqlx::query_as(
        "SELECT f.finding_id, f.revision, c.recheck_contract
         FROM finding_experiments e JOIN finding_revisions f ON f.revision = e.finding_revision
         JOIN repair_candidates c ON c.comparison_revision = e.revision
         JOIN repair_approvals a USING (comparison_revision)
         WHERE e.experiment_id = $1 AND e.revision = $2 AND a.target_id = $3",
    )
    .bind(experiment)
    .bind(revision)
    .bind(target)
    .fetch_optional(&mut **tx)
    .await?
    .ok_or(ExperimentError::NotFound)?;
    current_finding(tx, &finding, version).await?;
    Ok(contract)
}

/// Read one coherent snapshot of a separately provisioned target Journal.
pub(super) async fn target_snapshot(
    pool: &PgPool,
) -> Result<Transaction<'_, Postgres>, ExperimentError> {
    let mut tx = pool.begin().await?;
    sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        .execute(&mut *tx)
        .await?;
    Ok(tx)
}

/// Atomically consume an exact, current owner approval for a known empty
/// evidence scope. The native executor may then perform one guarded write.
///
/// # Errors
/// Rejects expired, consumed, withdrawn, stale, misdirected and incomplete
/// permissions. A lost permit has to be reconciled by the owner.
pub async fn claim(
    origin: &str,
    recheck_url: &str,
    experiment: Uuid,
    revision: i64,
    target: Uuid,
) -> Result<RepairPermit, ExperimentError> {
    let pool = owner(origin).await?;
    let mut tx = pool.begin().await?;
    let contract = lock_candidate(&mut tx, experiment, revision, target).await?;
    let fresh = owner(recheck_url).await?;
    let mut snapshot = target_snapshot(&fresh).await?;
    let journal = contract.clean_journal(&mut snapshot).await?;
    snapshot.commit().await?;
    let permit: RepairPermit = sqlx::query_as(
        "WITH approved AS (
            SELECT a.*, c.native_scope, c.native_id, c.baseline_sha256, c.comparison_sha256,
                   c.image_sha256, e.report #>> '{recovery,original_memory}' AS original_memory,
                   e.report #>> '{recovery,replacement_memory}' AS replacement_memory
              FROM repair_approvals a JOIN repair_candidates c USING (comparison_revision)
              JOIN finding_experiments e ON e.revision = c.comparison_revision
              JOIN repair_targets t ON t.target_id = a.target_id AND t.native_scope = c.native_scope
                                   AND t.comparison_revision = a.comparison_revision AND t.declined_at IS NULL
                AND t.baseline_sha256 = c.baseline_sha256
             WHERE a.comparison_revision = $1 AND a.target_id = $2 AND e.withdrawn_at IS NULL
             FOR SHARE OF e, a, t
         ), issued AS (
            INSERT INTO repair_applications (application_id, comparison_revision, target_id, target_journal)
            SELECT $3, comparison_revision, target_id, $4 FROM approved
             WHERE expires_at_seconds > extract(epoch FROM clock_timestamp())
               AND original_memory <> replacement_memory
            ON CONFLICT DO NOTHING RETURNING application_id
         )
         SELECT approved.*, issued.application_id FROM approved CROSS JOIN issued",
    )
    .bind(revision)
    .bind(target)
    .bind(Uuid::new_v4())
    .bind(journal)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::Invalid("repair permission unavailable or already used"))?;
    tx.commit().await?;
    Ok(permit)
}

/// Locked owner view, also used when binding the independent recheck.
#[derive(sqlx::FromRow)]
pub(super) struct Application {
    pub(super) comparison_revision: i64,
    pub(super) target_journal: Uuid,
    pub(super) native_id: String,
    pub(super) replacement: String,
    pub(super) contract: Json<RecheckContract>,
    issued_at_micros: i64,
    receipt: Option<Json<ApplicationReceipt>>,
}

impl Application {
    /// Only committed repairs may reserve or submit post-application tasks.
    pub(super) fn committed(&self) -> bool {
        self.receipt
            .as_ref()
            .is_some_and(|r| r.commit == Commit::Committed)
    }

    /// Serialize receipt, reservation and verification for this application.
    pub(super) async fn load(tx: &mut PgConnection, id: Uuid) -> Result<Self, ExperimentError> {
        sqlx::query_as(
            "SELECT d.comparison_revision, d.target_journal, d.receipt,
                    (extract(epoch FROM d.issued_at) * 1000000)::bigint AS issued_at_micros,
                    c.native_id, c.recheck_contract AS contract,
                    e.report #>> '{recovery,replacement_memory}' AS replacement
             FROM repair_applications d JOIN repair_candidates c USING (comparison_revision)
             JOIN finding_experiments e ON e.revision = d.comparison_revision
             WHERE d.application_id = $1 FOR UPDATE OF d",
        )
        .bind(id)
        .fetch_optional(tx)
        .await?
        .ok_or(ExperimentError::NotFound)
    }
}

/// Retain even partial or unknown outcomes. A successful receipt additionally
/// needs the fresh native write independently read through the Journal.
///
/// # Errors
/// Rejects unrelated events, reused scopes, malformed digests and conflicting retries.
pub async fn record(
    origin: &str,
    recheck_url: Option<&str>,
    receipt: ApplicationReceipt,
) -> Result<RepairApproval, ExperimentError> {
    let pool = owner(origin).await?;
    let mut tx = pool.begin().await?;
    let app = Application::load(&mut tx, receipt.application_id).await?;
    if let Some(previous) = app.receipt {
        if previous.0 != receipt {
            return Err(ExperimentError::Conflict);
        }
    } else {
        if let Some(event) = receipt.validate()? {
            let fresh =
                owner(recheck_url.ok_or(ExperimentError::Invalid("missing target Journal"))?)
                    .await?;
            let mut snapshot = target_snapshot(&fresh).await?;
            let journal = app
                .contract
                .committed_journal(
                    &mut snapshot,
                    app.issued_at_micros,
                    event,
                    &app.native_id,
                    &app.replacement,
                )
                .await?;
            if journal != app.target_journal {
                return Err(ExperimentError::Invalid("the receipt Journal changed"));
            }
            snapshot.commit().await?;
        }
        sqlx::query("UPDATE repair_applications SET receipt = $2 WHERE application_id = $1")
            .bind(receipt.application_id)
            .bind(Json(&receipt))
            .execute(&mut *tx)
            .await?;
    }
    let approval = read_approval(&mut tx, app.comparison_revision).await?;
    tx.commit().await?;
    Ok(approval)
}
