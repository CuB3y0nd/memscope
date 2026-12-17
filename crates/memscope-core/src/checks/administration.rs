//! Approve immutable rules and expose owner access to the shared check workflow.

use memscope_protocol::{
    CheckMode, CheckQuestion, EventRef, JournalPosition, Observation, RuleRef,
};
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
        let prepared = PreparedApproval::new(source, declaration, source_id, basis, policy)?;
        let mut tx = self.pool.begin().await?;
        let reference = prepared.activate(&mut tx, &self.actor, None).await?;
        tx.commit().await?;
        Ok(reference)
    }

    /// Revoke a binding at the committed Journal boundary and retain historical results.
    ///
    /// # Errors
    /// Reports an unavailable revision or a storage failure.
    pub async fn revoke(&self, rule: &RuleRef) -> Result<(), RuleError> {
        let mut tx = self.pool.begin().await?;
        revoke(&mut tx, &self.actor, rule).await?;
        tx.commit().await?;
        Ok(())
    }
}

/// One exact source and independently described policy, validated before activation.
pub(super) struct PreparedApproval<'a> {
    source: &'a str,
    source_id: &'a str,
    basis: &'a str,
    policy: RuleApproval,
    rule: CompiledRule,
    kind: &'static str,
    source_kind: &'static str,
}

impl<'a> PreparedApproval<'a> {
    /// Share the approved compiler, mode and independent-reference constraints.
    pub(super) fn new(
        source: &'a str,
        declaration: &str,
        source_id: &'a str,
        basis: &'a str,
        policy: RuleApproval,
    ) -> Result<Self, RuleError> {
        let rule = declaration_from(source, declaration)?;
        let continuous = policy.mode == CheckMode::Continuous;
        if continuous && !supports_continuous(&rule) {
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
        let (kind, source_kind) = subject_scope(rule.subject()).ok_or(RuleError::Unsupported)?;
        Ok(Self {
            source,
            source_id,
            basis,
            policy,
            rule,
            kind,
            source_kind,
        })
    }

    /// Require a registered source with the compiled declaration's actual role.
    pub(super) async fn verify_source(&self, tx: &mut PgConnection) -> Result<(), RuleError> {
        let registered: bool = sqlx::query_scalar(
            "SELECT EXISTS (SELECT 1 FROM journal_sources WHERE source_id = $1 AND kind = $2)",
        )
        .bind(self.source_id)
        .bind(self.source_kind)
        .fetch_one(tx)
        .await?;
        if !registered {
            return Err(RuleError::Invalid);
        }
        Ok(())
    }

    /// Activate both CLI and browser approvals at the current commit boundary.
    /// Replacement ends the old revision's admission interval at this same cut.
    pub(super) async fn activate(
        &self,
        tx: &mut PgConnection,
        actor: &CheckActor,
        replaces: Option<&RuleRef>,
    ) -> Result<RuleRef, RuleError> {
        let through = cursor(tx).await?;
        let previous_revision: i64 = if let Some(previous) = replaces {
            sqlx::query_scalar(
                "UPDATE rule_bindings SET superseded_through = $3
                 WHERE rule_id = $1 AND revision::text = $2 AND NOT private
                   AND registered_check IS NULL
                   AND revoked_at IS NULL AND superseded_through IS NULL
                 RETURNING revision",
            )
            .bind(&previous.id)
            .bind(&previous.revision)
            .bind(through)
            .fetch_optional(&mut *tx)
            .await?
            .ok_or(RuleError::Conflict)?
        } else {
            0
        };
        let revision = previous_revision.checked_add(1).ok_or(RuleError::Invalid)?;
        let id = Uuid::new_v4().to_string();
        let written = sqlx::query(
            "INSERT INTO rule_bindings
                (rule_id, revision, previous_rule_id, source_id, subject_kind, rule_name, rule_source,
                 definition_digest, compiler_environment, parameter, approval_basis, approved_by,
                 approved_through, continuous_through, private, attestation_allowed,
                 empty_reference_allowed, fact_supply_verified)
             SELECT $1, $2, $3, source_id, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17
             FROM journal_sources WHERE source_id = $18 AND kind = $19",
        )
        .bind(&id)
        .bind(revision)
        .bind(replaces.map(|rule| rule.id.as_str()))
        .bind(self.kind)
        .bind(self.rule.name())
        .bind(self.source)
        .bind(self.rule.source_digest().as_slice())
        .bind(Json(environment(&self.rule)))
        .bind(self.rule.parameter())
        .bind(self.basis)
        .bind(&actor.principal)
        .bind(through)
        .bind((self.policy.mode == CheckMode::Continuous).then_some(through))
        .bind(self.policy.private)
        .bind(self.policy.attestation_allowed)
        .bind(self.policy.empty_reference_allowed)
        .bind(self.policy.fact_supply_verified)
        .bind(self.source_id)
        .bind(self.source_kind)
        .execute(tx)
        .await?;
        if written.rows_affected() != 1 {
            return Err(RuleError::Invalid);
        }
        Ok(RuleRef {
            id,
            revision: revision.to_string(),
        })
    }
}

/// Stop new checks under an exact active approval. Held rules require the owner.
pub(super) async fn revoke(
    tx: &mut PgConnection,
    actor: &CheckActor,
    rule: &RuleRef,
) -> Result<(), RuleError> {
    let through = cursor(tx).await?;
    let result = sqlx::query(
        "UPDATE rule_bindings SET revoked_at = clock_timestamp(), revoked_through = $3, revoked_by = $5
         WHERE rule_id = $1 AND revision::text = $2 AND (NOT private OR $4)
           AND revoked_at IS NULL AND superseded_through IS NULL",
    )
    .bind(&rule.id)
    .bind(&rule.revision)
    .bind(through)
    .bind(actor.owner)
    .bind(&actor.principal)
    .execute(&mut *tx)
    .await?;
    if result.rows_affected() == 1 {
        return Ok(());
    }
    let completed: bool = sqlx::query_scalar(
        "SELECT EXISTS (SELECT 1 FROM rule_bindings
         WHERE rule_id = $1 AND revision::text = $2 AND (NOT private OR $3) AND revoked_by = $4)",
    )
    .bind(&rule.id)
    .bind(&rule.revision)
    .bind(actor.owner)
    .bind(&actor.principal)
    .fetch_one(tx)
    .await?;
    if !completed {
        return Err(RuleError::NotFound);
    }
    Ok(())
}

/// Actual Journal kind and capture role for a supported declaration.
pub(super) fn subject_scope(subject: &str) -> Option<(&'static str, &'static str)> {
    match subject {
        "Retrieval" => Some(("retrieval", "backend")),
        "StateObserved" => Some(("state_observed", "backend")),
        "ContextUse" => Some(("context_use", "execution")),
        "TaskResult" => Some(("task_result", "execution")),
        _ => None,
    }
}

/// Continuous admission currently supports deterministic rules without references.
pub(super) fn supports_continuous(rule: &CompiledRule) -> bool {
    rule.parameter().is_none() && !rule.primitives().any(|name| name.starts_with("semantic."))
}

/// Actual approved rule metadata, before admitting any reference or subject.
#[derive(FromRow)]
pub(super) struct Binding {
    /// Raw source to compile under the frozen environment.
    pub(super) rule_source: Option<String>,
    /// Authority's immutable source fingerprint.
    pub(super) definition_digest: Vec<u8>,
    /// Required compiler contract.
    pub(super) compiler_environment: Option<Json<Value>>,
    /// Fixed runtime definition, when this approval has no compiler source.
    pub(super) registered_check: Option<String>,
    /// Approved condition for the registered evidence profile.
    pub(super) registered_question: Option<Json<CheckQuestion>>,
    /// Display name and exact declaration.
    pub(super) rule_name: String,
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
        let source = self.rule_source.as_deref().ok_or(RuleError::Unsupported)?;
        let rule = declaration_from(source, &self.rule_name)?;
        if self.definition_digest != rule.source_digest().as_slice()
            || self.compiler_environment.as_ref().map(|value| &value.0) != Some(&environment(&rule))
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
         AND (NOT $5 OR (position > $6 AND ($7::bigint IS NULL OR position <= $7)))",
    )
    .bind(&event.source_id)
    .bind(&event.event_id)
    .bind(&binding.subject_kind)
    .bind(through)
    .bind(binding.mode() == CheckMode::Continuous)
    .bind(binding.approved_through)
    .bind(binding.superseded_through)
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
