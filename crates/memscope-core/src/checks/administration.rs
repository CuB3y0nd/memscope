//! Approve immutable rules and expose owner access to the shared check workflow.

use memscope_protocol::{CheckMode, EventRef, JournalPosition, Observation, RuleRef};
use memscope_spec::{CompiledRule, SourceError, compile_source};
use serde_json::{Value, json};
use sqlx::postgres::PgPoolOptions;
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection, PgPool};
use uuid::Uuid;

use super::access::CheckActor;

/// Local owner decisions fixed when approving a declaration.
#[derive(Default)]
pub struct RuleApproval {
    /// Select explicitly or admit matching committed evidence after approval.
    pub mode: CheckMode,
    /// Restrict this rule and its observations' evaluation signals to the owner.
    pub private: bool,
    /// This obligation can use an independent personal statement.
    pub attestation_allowed: bool,
    /// The underlying protocol admits an explicitly empty reference.
    pub empty_reference_allowed: bool,
    /// Approval establishes concrete fact supply as an obligation for this scope.
    pub fact_supply_verified: bool,
}

/// Bounded failures exposed by check administration and submission.
#[derive(Debug, thiserror::Error)]
pub enum RuleError {
    /// Source analysis rejected the specified declaration.
    #[error("invalid rule source: {0}")]
    Source(#[from] SourceError),
    /// No permission to perform this operation.
    #[error("not authorized for this check operation")]
    Forbidden,
    /// The requested revision or subject is unavailable in this scope.
    #[error("the rule, subject, or check is unavailable")]
    NotFound,
    /// Input validation failed.
    #[error("invalid rule, reference, or selection")]
    Invalid,
    /// The approved evidence policy needs stronger independent proof.
    #[error("the rule requires stronger independent evidence")]
    StrongerReferenceRequired,
    /// The rule needs a resolver outside the supported preview.
    #[error("the rule requires evidence capabilities unavailable in this deployment")]
    Unsupported,
    /// Another revision or request already owns this precondition.
    #[error("the input revision changed or the request ID was reused with different data")]
    Conflict,
    /// Persisted semantic preparation could not be reproduced or verified.
    #[error("independent judgment does not match the admitted evidence")]
    InvalidJudgment,
    /// The runtime resolver could not interpret this approved version.
    #[error(transparent)]
    Evaluation(#[from] memscope_spec::EvaluationError),
    /// PostgreSQL could not serve the operation.
    #[error("check storage failure: {0}")]
    Storage(#[from] sqlx::Error),
    /// Stored JSON failed its typed serialization contract.
    #[error("invalid check document: {0}")]
    Json(#[from] serde_json::Error),
}

/// Core access using a local Journal owner DSN. External calls use scoped actors.
pub struct RuleAdministration {
    /// Actual PostgreSQL owner connection.
    pub(super) pool: PgPool,
    /// Authenticated database identity for audit.
    pub(super) actor: CheckActor,
}

impl RuleAdministration {
    /// Open the initialized Journal as its configured administrator.
    ///
    /// # Errors
    /// Reports database connection and identity lookup failures.
    pub async fn connect(url: &str) -> Result<Self, RuleError> {
        let pool = PgPoolOptions::new().max_connections(2).connect(url).await?;
        let principal: String = sqlx::query_scalar("SELECT current_user::text")
            .fetch_one(&pool)
            .await?;
        Ok(Self {
            pool,
            actor: CheckActor::owner(format!("database:{principal}")),
        })
    }

    /// Approve a supported declaration for one actually registered source.
    /// Keep the source, compiler environment and policy immutable.
    ///
    /// # Errors
    /// Rejects invalid syntax, unavailable resolvers and mismatched sources or policy.
    pub async fn approve(
        &self,
        source: &str,
        declaration: &str,
        source_id: &str,
        basis: &str,
        policy: RuleApproval,
    ) -> Result<RuleRef, RuleError> {
        let rule = declaration_from(source, declaration)?;
        let continuous = policy.mode == CheckMode::Continuous;
        if continuous
            && (rule.parameter().is_some()
                || rule.primitives().any(|name| name.starts_with("semantic.")))
        {
            return Err(RuleError::Unsupported);
        }
        if !valid_text(basis, 1024)
            || (rule.parameter().is_none()
                && (policy.attestation_allowed || policy.empty_reference_allowed))
            || (rule.subject() == "Retrieval" && !policy.fact_supply_verified)
            || (rule.subject() == "ContextUse" && (!policy.private || !policy.fact_supply_verified))
            || (policy.fact_supply_verified
                && !rule.primitives().any(|name| name == "semantic.entails"))
        {
            return Err(RuleError::Invalid);
        }
        let (kind, source_kind) = match rule.subject() {
            "Retrieval" => ("retrieval", "backend"),
            "StateObserved" => ("state_observed", "backend"),
            "ContextUse" => ("context_use", "execution"),
            _ => ("task_result", "execution"),
        };
        let mut tx = self.pool.begin().await?;
        let through = cursor(&mut tx).await?;
        let id = Uuid::new_v4().to_string();
        let written = sqlx::query(
            "INSERT INTO rule_bindings
                (rule_id, source_id, subject_kind, rule_name, rule_source, source_digest,
                 compiler_environment, parameter, approval_basis, approved_through, continuous_through, private,
                 attestation_allowed, empty_reference_allowed, fact_supply_verified)
             SELECT $1, source_id, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14
             FROM journal_sources WHERE source_id = $15 AND kind = $16",
        )
        .bind(&id)
        .bind(kind)
        .bind(declaration)
        .bind(source)
        .bind(rule.source_digest().as_slice())
        .bind(Json(environment(&rule)))
        .bind(rule.parameter())
        .bind(basis)
        .bind(through)
        .bind(continuous.then_some(through))
        .bind(policy.private)
        .bind(policy.attestation_allowed)
        .bind(policy.empty_reference_allowed)
        .bind(policy.fact_supply_verified)
        .bind(source_id)
        .bind(source_kind)
        .execute(&mut *tx)
        .await?;
        if written.rows_affected() != 1 {
            return Err(RuleError::Invalid);
        }
        tx.commit().await?;
        Ok(RuleRef {
            id,
            revision: "1".to_owned(),
        })
    }

    /// Revoke a binding at the committed Journal boundary and retain historical results.
    ///
    /// # Errors
    /// Reports an unavailable revision or a storage failure.
    pub async fn revoke(&self, rule: &RuleRef) -> Result<(), RuleError> {
        let mut tx = self.pool.begin().await?;
        let through = cursor(&mut tx).await?;
        let result = sqlx::query(
            "UPDATE rule_bindings SET revoked_at = clock_timestamp(), revoked_through = $3
             WHERE rule_id = $1 AND revision::text = $2 AND revoked_at IS NULL",
        )
        .bind(&rule.id)
        .bind(&rule.revision)
        .bind(through)
        .execute(&mut *tx)
        .await?;
        if result.rows_affected() != 1 {
            return Err(RuleError::NotFound);
        }
        tx.commit().await?;
        Ok(())
    }
}

/// Actual approved rule metadata, before admitting any reference or subject.
#[derive(FromRow)]
pub(super) struct Binding {
    /// Raw source to compile under the frozen environment.
    pub(super) rule_source: String,
    /// Authority's immutable source fingerprint.
    pub(super) source_digest: Vec<u8>,
    /// Required compiler contract.
    pub(super) compiler_environment: Json<Value>,
    /// Display name and exact declaration.
    pub(super) rule_name: String,
    /// Source registered to this binding.
    pub(super) source_id: String,
    /// Actual observation kind.
    pub(super) subject_kind: String,
    /// Approval's committed cutoff. Continuous subjects must follow it.
    pub(super) approved_through: i64,
    /// Last processed Journal position for Continuous bindings only.
    pub(super) continuous_through: Option<i64>,
    /// Only the independent owner may read this binding or its evaluation.
    pub(super) private: bool,
    /// Compiled independent parameter, when declared.
    pub(super) parameter: Option<String>,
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
    /// Verify exact compiler identity against the approved bytes.
    pub(super) fn compile(&self) -> Result<CompiledRule, RuleError> {
        let rule = declaration_from(&self.rule_source, &self.rule_name)?;
        if self.source_digest != rule.source_digest().as_slice()
            || self.compiler_environment.0 != environment(&rule)
        {
            return Err(RuleError::Unsupported);
        }
        Ok(rule)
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
    rule: &RuleRef,
    lock: bool,
) -> Result<Binding, RuleError> {
    let query = if lock {
        "SELECT * FROM rule_bindings WHERE rule_id = $1 AND revision::text = $2
         AND (NOT private OR $3) AND revoked_at IS NULL FOR UPDATE"
    } else {
        "SELECT * FROM rule_bindings WHERE rule_id = $1 AND revision::text = $2
         AND (NOT private OR $3) AND revoked_at IS NULL"
    };
    sqlx::query_as(query)
        .bind(&rule.id)
        .bind(&rule.revision)
        .bind(actor.owner)
        .fetch_optional(tx)
        .await?
        .ok_or(RuleError::NotFound)
}

/// Resolve the original observation only in the approved source and kind.
pub(super) async fn subject(
    tx: &mut PgConnection,
    binding: &Binding,
    event: &EventRef,
    through: i64,
) -> Result<Observation, RuleError> {
    if event.source_id != binding.source_id {
        return Err(RuleError::NotFound);
    }
    let Json(observation) = sqlx::query_scalar(
        "SELECT observation FROM journal_events WHERE source_id = $1 AND event_id = $2
         AND observation #>> '{payload,kind}' = $3 AND position <= $4
         AND (NOT $5 OR position > $6)",
    )
    .bind(&event.source_id)
    .bind(&event.event_id)
    .bind(&binding.subject_kind)
    .bind(through)
    .bind(binding.mode() == CheckMode::Continuous)
    .bind(binding.approved_through)
    .fetch_optional(tx)
    .await?
    .ok_or(RuleError::NotFound)?;
    Ok(observation)
}

/// Read the committed cutoff without contending with Target ingestion.
pub(super) async fn committed(tx: &mut PgConnection) -> Result<i64, RuleError> {
    Ok(
        sqlx::query_scalar("SELECT position FROM journal_cursor WHERE singleton")
            .fetch_one(tx)
            .await?,
    )
}

/// Serialize activation and revocation against Journal commit order.
pub(super) async fn cursor(tx: &mut PgConnection) -> Result<i64, RuleError> {
    Ok(
        sqlx::query_scalar("SELECT position FROM journal_cursor WHERE singleton FOR SHARE")
            .fetch_one(tx)
            .await?,
    )
}

/// Convert a validated stored Journal cut without losing its decimal precision.
pub(super) fn position(value: i64) -> Result<JournalPosition, RuleError> {
    JournalPosition::try_from(value.to_string()).map_err(|_| RuleError::Invalid)
}

/// Check bounded operator text without altering the supplied evidence.
pub(super) fn valid_text(text: &str, max: usize) -> bool {
    !text.trim().is_empty() && text.len() <= max
}

/// Resolve one supported local declaration from the canonical compiler.
fn declaration_from(source: &str, name: &str) -> Result<CompiledRule, RuleError> {
    let rule = compile_source(source)?
        .into_iter()
        .find(|rule| rule.name() == name)
        .ok_or(RuleError::NotFound)?;
    if !rule.supports_local_check() {
        return Err(RuleError::Unsupported);
    }
    Ok(rule)
}

/// Pin the exact evaluator contract alongside approved source bytes.
fn environment(rule: &CompiledRule) -> Value {
    let environment = rule.environment();
    json!({
        "language": environment.language,
        "observation_types": environment.observation_types,
        "primitives": environment.primitives,
    })
}
