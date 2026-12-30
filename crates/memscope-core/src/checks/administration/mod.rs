//! Approve immutable checks and expose owner access to the shared check workflow.

mod explanation;
mod settings;

pub(crate) use explanation::visible_check;

use super::profile::Profile;
use memscope_protocol::check::{CheckMode, CheckQuestion, CheckRef};
use memscope_protocol::evidence::{EventRef, JournalPosition};
use memscope_protocol::observation::Observation;
use sqlx::postgres::PgPoolOptions;
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection, PgPool};

use super::access::CheckActor;

/// Bounded failures exposed by check administration and submission.
#[derive(Debug, thiserror::Error)]
pub enum CheckError {
    /// No permission to perform this operation.
    #[error("not authorized for this check operation")]
    Forbidden,
    /// The requested revision or subject is unavailable in this scope.
    #[error("the approval, subject, or check is unavailable")]
    NotFound,
    /// Input validation failed.
    #[error("invalid check, reference, or selection")]
    Invalid,
    /// The approved evidence policy needs stronger independent proof.
    #[error("the check requires stronger independent evidence")]
    StrongerReferenceRequired,
    /// The check needs a resolver outside the supported preview.
    #[error("the check requires evidence capabilities unavailable in this deployment")]
    Unsupported,
    /// Another revision or request already owns this precondition.
    #[error("the input revision changed or the request ID was reused with different data")]
    Conflict,
    /// Persisted semantic preparation could not be reproduced or verified.
    #[error("independent judgment does not match the admitted evidence")]
    InvalidJudgment,
    /// PostgreSQL could not serve the operation.
    #[error("check storage failure: {0}")]
    Storage(#[from] sqlx::Error),
    /// Stored JSON failed its typed serialization contract.
    #[error("invalid check document: {0}")]
    Json(#[from] serde_json::Error),
}

/// Core access using a local Journal owner DSN. External calls use scoped actors.
pub struct CheckAdministration {
    /// Actual PostgreSQL owner connection.
    pub(super) pool: PgPool,
    /// Authenticated database identity for audit.
    pub(super) actor: CheckActor,
}

impl CheckAdministration {
    /// Open the initialized Journal as its configured administrator.
    ///
    /// # Errors
    /// Reports database connection and identity lookup failures.
    pub async fn connect(url: &str) -> Result<Self, CheckError> {
        let pool = PgPoolOptions::new().max_connections(2).connect(url).await?;
        let principal: String = sqlx::query_scalar("SELECT current_user::text")
            .fetch_one(&pool)
            .await?;
        Ok(Self {
            pool,
            actor: CheckActor::owner(format!("database:{principal}")),
        })
    }

    /// Revoke a binding at the committed Journal boundary and retain historical results.
    ///
    /// # Errors
    /// Reports an unavailable revision or a storage failure.
    pub async fn revoke(&self, check: &CheckRef) -> Result<(), CheckError> {
        let mut tx = self.pool.begin().await?;
        revoke(&mut tx, &self.actor, check).await?;
        tx.commit().await?;
        Ok(())
    }
}

/// Stop new checks under an exact active approval. Held checks require the owner.
pub(super) async fn revoke(
    tx: &mut PgConnection,
    actor: &CheckActor,
    check: &CheckRef,
) -> Result<(), CheckError> {
    let through = cursor(tx).await?;
    let result = sqlx::query(
        "UPDATE check_bindings SET revoked_at = clock_timestamp(), revoked_through = $3, revoked_by = $5
         WHERE approval_id = $1 AND revision::text = $2 AND (NOT private OR $4)
           AND revoked_at IS NULL AND superseded_through IS NULL",
    )
    .bind(&check.id)
    .bind(&check.revision)
    .bind(through)
    .bind(actor.owner)
    .bind(&actor.principal)
    .execute(&mut *tx)
    .await?;
    if result.rows_affected() == 1 {
        return Ok(());
    }
    let completed: bool = sqlx::query_scalar(
        "SELECT EXISTS (SELECT 1 FROM check_bindings
         WHERE approval_id = $1 AND revision::text = $2 AND (NOT private OR $3) AND revoked_by = $4)",
    )
    .bind(&check.id)
    .bind(&check.revision)
    .bind(actor.owner)
    .bind(&actor.principal)
    .fetch_one(tx)
    .await?;
    if !completed {
        return Err(CheckError::NotFound);
    }
    Ok(())
}

/// Actual approved check metadata, before admitting any reference or subject.
#[derive(FromRow)]
pub(super) struct Binding {
    /// Profile resolved from the approved, immutable preset.
    #[sqlx(rename = "registered_check", try_from = "String")]
    pub(super) profile: Profile,
    /// Approved fingerprint covers the reviewer question and evidence policy.
    pub(super) definition_digest: Vec<u8>,
    /// Condition for independent judgment.
    pub(super) registered_question: Json<CheckQuestion>,
    /// Separately approved disclosure and timing for the Analyst.
    pub(super) investigation_settings:
        Json<memscope_protocol::investigation::InvestigationSettings>,
    /// Operator-visible check name.
    pub(super) check_name: String,
    /// Source registered to this binding.
    pub(super) source_id: String,
    /// Actual observation kind.
    pub(super) subject_kind: String,
    /// Approval's committed cutoff. Continuous subjects must follow it.
    pub(super) approved_through: i64,
    /// Inclusive end of admission under a replaced approval.
    pub(super) superseded_through: Option<i64>,
    /// Last processed Journal position for Continuous bindings only.
    pub(super) continuous_through: Option<i64>,
    /// Only the independent owner may read this binding or its evaluation.
    pub(super) private: bool,
    /// Independent statements can supply this obligation.
    pub(super) attestation_allowed: bool,
    /// An explicitly empty reference has a qualified meaning.
    pub(super) empty_reference_allowed: bool,
    /// The binding approves a concrete fact supply obligation.
    pub(super) fact_supply_verified: bool,
}

impl Binding {
    /// Interpret the persisted approval mode without exposing the worker cursor.
    pub(super) fn mode(&self) -> CheckMode {
        check_mode(self.continuous_through)
    }
}

/// Selected bindings have no committed progress cursor.
pub(super) fn check_mode(continuous_through: Option<i64>) -> CheckMode {
    if continuous_through.is_some() {
        CheckMode::Continuous
    } else {
        CheckMode::Selected
    }
}

/// Resolve active approval before touching subject data. Lock on submission
/// to arbitrate concurrent replacements and serialize against revocation.
pub(super) async fn binding(
    tx: &mut PgConnection,
    actor: &CheckActor,
    check: &CheckRef,
    lock: bool,
) -> Result<Binding, CheckError> {
    let query = if lock {
        "SELECT * FROM check_bindings WHERE approval_id = $1 AND revision::text = $2
         AND (NOT private OR $3) AND revoked_at IS NULL FOR UPDATE"
    } else {
        "SELECT * FROM check_bindings WHERE approval_id = $1 AND revision::text = $2
         AND (NOT private OR $3) AND revoked_at IS NULL"
    };
    let binding = sqlx::query_as::<_, Binding>(query)
        .bind(&check.id)
        .bind(&check.revision)
        .bind(actor.owner)
        .fetch_optional(tx)
        .await?
        .ok_or(CheckError::NotFound)?;
    binding.verify_definition()?;
    Ok(binding)
}

/// Resolve the original observation only in the approved source and kind.
pub(super) async fn subject(
    tx: &mut PgConnection,
    binding: &Binding,
    event: &EventRef,
    through: i64,
    basis_position: Option<i64>,
) -> Result<Observation, CheckError> {
    if event.source_id != binding.source_id {
        return Err(CheckError::NotFound);
    }
    let Json(observation) = sqlx::query_scalar(
        "SELECT observation FROM journal_events WHERE source_id = $1 AND event_id = $2
         AND observation #>> '{payload,kind}' = $3 AND position <= $4
         AND (NOT $5 OR (COALESCE($8, position) > $6
                         AND COALESCE($8, position) <= $4
                         AND ($7::bigint IS NULL OR COALESCE($8, position) <= $7)))",
    )
    .bind(&event.source_id)
    .bind(&event.event_id)
    .bind(&binding.subject_kind)
    .bind(through)
    .bind(binding.mode() == CheckMode::Continuous)
    .bind(binding.approved_through)
    .bind(binding.superseded_through)
    .bind(basis_position)
    .fetch_optional(tx)
    .await?
    .ok_or(CheckError::NotFound)?;
    Ok(observation)
}

/// Read the committed cutoff without contending with Target ingestion.
pub(super) async fn committed(tx: &mut PgConnection) -> Result<i64, CheckError> {
    Ok(
        sqlx::query_scalar("SELECT position FROM journal_cursor WHERE singleton")
            .fetch_one(tx)
            .await?,
    )
}

/// Serialize activation and revocation against Journal commit order.
pub(super) async fn cursor(tx: &mut PgConnection) -> Result<i64, CheckError> {
    Ok(
        sqlx::query_scalar("SELECT position FROM journal_cursor WHERE singleton FOR SHARE")
            .fetch_one(tx)
            .await?,
    )
}

/// Convert a validated stored Journal cut without losing its decimal precision.
pub(super) fn position(value: i64) -> Result<JournalPosition, CheckError> {
    JournalPosition::try_from(value.to_string()).map_err(|_| CheckError::Invalid)
}

/// Check bounded operator text without altering the supplied evidence.
pub(super) fn valid_text(text: &str, max: usize) -> bool {
    !text.trim().is_empty() && text.len() <= max
}
