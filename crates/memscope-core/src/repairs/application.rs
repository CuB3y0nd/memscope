//! Issue one sealed native repair to the owner of a stopped target.
//!
//! Issuance and dispatch are distinct. Losing a reply leaves the application
//! unresolved, never eligible for another blind attempt.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::{NativeReplacement, RepairApproval};
use memscope_protocol::investigation::proposal::MAX_REPAIR_RECORDS;
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, PgPool, Postgres, Transaction, types::Json};
use uuid::Uuid;

use super::{ExperimentError, owner, read_approval, require_current_candidate};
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
    /// Frozen changes in the exact order tested on isolated copies.
    pub replacements: Json<Vec<NativeReplacement>>,
    /// The target can promote a completely prepared state under exclusion.
    pub staged: bool,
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
/// digests and an ordinary SDK event for each committed replacement.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApplicationReceipt {
    application_id: Uuid,
    commit: Commit,
    before_points_sha256: Option<String>,
    after_points_sha256: Option<String>,
    mutation_events: Vec<EventRef>,
}

impl ApplicationReceipt {
    /// A complete set of distinct observed replacements is required for commit.
    fn validate(&self) -> Result<Option<&[EventRef]>, ExperimentError> {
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
        if self.mutation_events.len() > MAX_REPAIR_RECORDS
            || self
                .mutation_events
                .iter()
                .enumerate()
                .any(|(index, event)| self.mutation_events[..index].contains(event))
        {
            return Err(ExperimentError::Invalid("invalid native mutation set"));
        }
        match self.commit {
            Commit::Committed
                if !self.mutation_events.is_empty()
                    && self.before_points_sha256.is_some()
                    && self.after_points_sha256.is_some()
                    && self.before_points_sha256 != self.after_points_sha256 =>
            {
                Ok(Some(&self.mutation_events))
            }
            Commit::Rejected if self.mutation_events.is_empty() => Ok(None),
            Commit::Committed | Commit::Rejected => Err(ExperimentError::Invalid(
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
    require_current_candidate(tx, experiment, revision).await?;
    let Json(contract) = sqlx::query_scalar(
        "SELECT c.recheck_contract
         FROM finding_experiments e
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
/// evidence scope. The native executor may then perform the guarded repair.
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
            SELECT a.*, c.native_scope, c.replacements, c.baseline_sha256, c.comparison_sha256,
                   c.image_sha256, t.staged
              FROM repair_approvals a JOIN repair_candidates c USING (comparison_revision)
              JOIN finding_experiments e ON e.revision = c.comparison_revision
              JOIN repair_targets t ON t.target_id = a.target_id AND t.native_scope = c.native_scope
                                   AND t.comparison_revision = a.comparison_revision AND t.declined_at IS NULL
                AND t.baseline_sha256 = c.baseline_sha256
                AND t.staged
             WHERE a.comparison_revision = $1 AND a.target_id = $2 AND e.withdrawn_at IS NULL
             FOR SHARE OF e, a, t
         ), issued AS (
            INSERT INTO repair_applications (application_id, comparison_revision, target_id, target_journal)
            SELECT $3, comparison_revision, target_id, $4 FROM approved
             WHERE expires_at_seconds > extract(epoch FROM clock_timestamp())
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

/// Record the one promotion intent when the isolated native staging is ready.
///
/// # Errors
/// Denies superseded evidence, withdrawn or expired approval, a different
/// target mode, and any repeated attempt to authorize promotion.
pub async fn authorize_promotion(origin: &str, application: Uuid) -> Result<(), ExperimentError> {
    let pool = owner(origin).await?;
    let mut tx = pool.begin().await?;
    let (experiment, revision): (Uuid, i64) = sqlx::query_as(
        "SELECT e.experiment_id, d.comparison_revision
         FROM repair_applications d JOIN finding_experiments e ON e.revision = d.comparison_revision
         WHERE d.application_id = $1",
    )
    .bind(application)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::NotFound)?;
    require_current_candidate(&mut tx, experiment, revision).await?;
    let updated = sqlx::query(
        "WITH active AS (
            SELECT d.application_id
            FROM repair_applications d
            JOIN repair_approvals a ON a.comparison_revision = d.comparison_revision
                 AND a.target_id = d.target_id
            JOIN finding_experiments e ON e.revision = d.comparison_revision
            JOIN repair_targets t ON t.target_id = d.target_id
            WHERE d.application_id = $1 AND t.staged AND t.declined_at IS NULL
              AND e.withdrawn_at IS NULL AND a.expires_at_seconds > extract(epoch FROM clock_timestamp())
            FOR SHARE OF a, e, t
         )
         UPDATE repair_applications d SET promotion_authorized_at = clock_timestamp()
         FROM active WHERE d.application_id = active.application_id
           AND d.receipt IS NULL AND d.promotion_authorized_at IS NULL",
    )
    .bind(application)
    .execute(&mut *tx)
    .await?
    .rows_affected();
    if updated != 1 {
        return Err(ExperimentError::Invalid(
            "promotion approval unavailable or already used",
        ));
    }
    tx.commit().await?;
    Ok(())
}

/// Locked owner view, also used when binding the independent recheck.
#[derive(sqlx::FromRow)]
pub(super) struct Application {
    pub(super) comparison_revision: i64,
    pub(super) target_journal: Uuid,
    pub(super) replacements: Json<Vec<NativeReplacement>>,
    pub(super) contract: Json<RecheckContract>,
    issued_at_micros: i64,
    promotion_authorized: bool,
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
                    c.replacements, c.recheck_contract AS contract,
                    d.promotion_authorized_at IS NOT NULL AS promotion_authorized
             FROM repair_applications d JOIN repair_candidates c USING (comparison_revision)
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
        if let Some(events) = receipt.validate()? {
            if !app.promotion_authorized {
                return Err(ExperimentError::Invalid("missing native promotion intent"));
            }
            let fresh =
                owner(recheck_url.ok_or(ExperimentError::Invalid("missing target Journal"))?)
                    .await?;
            let mut snapshot = target_snapshot(&fresh).await?;
            let journal = app
                .contract
                .committed_journal(
                    &mut snapshot,
                    app.issued_at_micros,
                    events,
                    &app.replacements.0,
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
