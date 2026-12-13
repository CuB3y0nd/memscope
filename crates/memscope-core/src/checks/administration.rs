//! Local approval, revocation and evaluation using the Journal owner connection.

use memscope_protocol::{
    CheckResult, EventRef, JournalPosition, Observation, ObservationEvent, TaskResultDetails,
};
use memscope_spec::{CompiledRule, SourceError, compile_source};
use serde_json::{Value, json};
use sqlx::postgres::PgPoolOptions;
use sqlx::types::Json;
use sqlx::{PgConnection, PgPool, Row};
use uuid::Uuid;

/// Failures of the local rule administration operations.
#[derive(Debug, thiserror::Error)]
pub enum RuleError {
    /// The source failed static analysis.
    #[error("invalid rule source: {0}")]
    Source(#[from] SourceError),
    /// The declaration is not present in the selected source.
    #[error("rule declaration not found")]
    RuleNotFound,
    /// The approval lacks a basis or an eligible registered source.
    #[error("approval requires an eligible registered source and a bounded basis")]
    InvalidApproval,
    /// The local Selected evaluator cannot resolve this declaration.
    #[error("rule exceeds the supported local TaskResult or Retrieval profile")]
    Unsupported,
    /// The binding is absent, revoked, or has a different source scope.
    #[error("no active approval for the selected source")]
    NoApproval,
    /// Compiling against a changed environment requires renewed approval.
    #[error("approval does not match this compiler environment")]
    ChangedEnvironment,
    /// The original subject is missing, a different kind, or beyond the cut.
    #[error("no recorded subject of the approved kind at the requested position")]
    NoSubject,
    /// The supplied cut is ahead of the Journal.
    #[error("knowledge boundary is ahead of the Journal")]
    FuturePosition,
    /// A check already owns this logical subject with a different selection.
    #[error("the subject was already selected with a different basis")]
    AlreadySelected,
    /// The independent input is absent or is outside the approved binding.
    #[error("no valid independent input for the selected rule")]
    InvalidInput,
    /// The same input and provenance were already approved for this rule.
    #[error("the independent input was already approved for the selected rule")]
    DuplicateInput,
    /// The requested check is absent or awaiting an approved judgment.
    #[error("no stored private check result")]
    NoCheck,
    /// The verdict is unavailable, conflicts, or lacks approved evidence.
    #[error("the judgment does not match an admitted request and its evidence")]
    InvalidJudgment,
    /// Evaluation could not resolve the approved rule.
    #[error(transparent)]
    Evaluation(#[from] memscope_spec::EvaluationError),
    /// PostgreSQL could not serve the administrative operation.
    #[error("rule administration storage failure: {0}")]
    Storage(#[from] sqlx::Error),
}

/// Rule operations for a local operator with an owner connection to an
/// initialized Journal. Do not construct this from browser or MCP requests.
/// A deployment grants these privileges by restricting the database DSN.
pub struct RuleAdministration {
    /// Owner connection pool. A read or ingest bearer token cannot open it.
    pub(super) pool: PgPool,
}

impl RuleAdministration {
    /// Connect to an initialized local Journal using its owner DSN.
    ///
    /// # Errors
    /// Returns a connection error when the supplied DSN cannot open storage.
    pub async fn connect(database_url: &str) -> Result<Self, RuleError> {
        Ok(Self {
            pool: PgPoolOptions::new()
                .max_connections(2)
                .connect(database_url)
                .await?,
        })
    }

    /// Approve one frozen declaration for the observed source's role.
    ///
    /// A fresh approval gets a new identity. Approving does not select any
    /// subjects. The cursor lock records the cut atomically with the approval.
    ///
    /// # Errors
    /// Rejects unsupported expressions, unknown sources and missing or oversized
    /// bases. PostgreSQL must grant write authority over the approval store.
    pub async fn approve(
        &self,
        source: &str,
        declaration: &str,
        source_id: &str,
        basis: &str,
    ) -> Result<String, RuleError> {
        if !valid_basis(basis) {
            return Err(RuleError::InvalidApproval);
        }
        let rule = declaration_from(source, declaration)?;
        let source_kind = if rule.subject() == "Retrieval" {
            "backend"
        } else {
            "execution"
        };
        let rule_id = Uuid::new_v4().to_string();
        let mut tx = self.pool.begin().await?;
        let through = sqlx::query_scalar::<_, i64>(
            "SELECT position FROM journal_cursor WHERE singleton FOR SHARE",
        )
        .fetch_one(&mut *tx)
        .await?;
        let inserted = sqlx::query(
            "INSERT INTO rule_bindings
                 (rule_id, source_id, rule_name, rule_source, source_digest,
                  compiler_environment, approval_basis, approved_through)
             SELECT $1, source_id, $2, $3, $4, $5, $6, $7
               FROM journal_sources WHERE kind = $9 AND source_id = $8",
        )
        .bind(&rule_id)
        .bind(declaration)
        .bind(source)
        .bind(rule.source_digest().as_slice())
        .bind(Json(environment(&rule)))
        .bind(basis)
        .bind(through)
        .bind(source_id)
        .bind(source_kind)
        .execute(&mut *tx)
        .await?;
        if inserted.rows_affected() == 0 {
            return Err(RuleError::InvalidApproval);
        }
        tx.commit().await?;
        Ok(rule_id)
    }

    /// Revoke one approval atomically with the current Journal cut.
    ///
    /// The operation does not remove an earlier check or restore eligibility.
    ///
    /// # Errors
    /// Reports an absent or already revoked binding.
    pub async fn revoke(&self, rule_id: &str) -> Result<(), RuleError> {
        let mut tx = self.pool.begin().await?;
        let through = sqlx::query_scalar::<_, i64>(
            "SELECT position FROM journal_cursor WHERE singleton FOR SHARE",
        )
        .fetch_one(&mut *tx)
        .await?;
        let revoked = sqlx::query(
            "UPDATE rule_bindings SET revoked_at = clock_timestamp(), revoked_through = $2
              WHERE rule_id = $1 AND revoked_at IS NULL",
        )
        .bind(rule_id)
        .bind(through)
        .execute(&mut *tx)
        .await?;
        if revoked.rows_affected() == 0 {
            return Err(RuleError::NoApproval);
        }
        tx.commit().await?;
        Ok(())
    }

    /// Apply one active approval to an actual event at an explicit cut, without
    /// a native backend or model call. The same rule, event and cut are
    /// idempotent. A different cut cannot overwrite an earlier result.
    ///
    /// # Errors
    /// Rejects a missing subject, future cut, revoked or out-of-scope binding,
    /// changed compiler environment and a different cut for an existing check.
    pub async fn evaluate(
        &self,
        rule_id: &str,
        subject: EventRef,
        through: JournalPosition,
    ) -> Result<CheckResult, RuleError> {
        let mut tx = self.pool.begin().await?;
        let rule = active_rule(&mut tx, rule_id, &subject.source_id).await?;
        if rule.subject() != "TaskResult" {
            return Err(RuleError::Unsupported);
        }
        let event = observed_subject(&mut tx, &subject, through, "task_result").await?;
        let ObservationEvent::TaskResult { outcome, .. } = event.payload else {
            return Err(RuleError::NoSubject);
        };
        let evaluation = rule.evaluate(Some((&subject.source_id, &event)), None)?;
        let result = CheckResult {
            check_id: Uuid::new_v4().to_string(),
            rule_id: rule_id.to_owned(),
            rule_name: rule.name().to_owned(),
            subject,
            through,
            checked_at: jiff::Timestamp::now().to_string(),
            outcome: evaluation.outcome,
            requirements: evaluation.requirements,
            details: TaskResultDetails {
                observed_outcome: outcome,
                sequence_read: evaluation.sequence_read,
                observed_sequence: event.sequence.filter(|_| evaluation.sequence_read),
            },
        };

        // The unique key arbitrates concurrent selection. A subsequent SQL
        // statement sees the winning transaction's immutable row.
        let inserted = sqlx::query(
            "INSERT INTO selected_checks (check_id, rule_id, source_id, event_id, result)
             VALUES ($1, $2, $3, $4, $5)
             ON CONFLICT (rule_id, source_id, event_id) DO NOTHING",
        )
        .bind(&result.check_id)
        .bind(rule_id)
        .bind(&result.subject.source_id)
        .bind(&result.subject.event_id)
        .bind(Json(&result))
        .execute(&mut *tx)
        .await?;
        let stored = if inserted.rows_affected() == 0 {
            let Json(existing) = sqlx::query_scalar::<_, Json<CheckResult>>(
                "SELECT result FROM selected_checks
                  WHERE rule_id = $1 AND source_id = $2 AND event_id = $3",
            )
            .bind(rule_id)
            .bind(&result.subject.source_id)
            .bind(&result.subject.event_id)
            .fetch_one(&mut *tx)
            .await?;
            if existing.through != through {
                return Err(RuleError::AlreadySelected);
            }
            existing
        } else {
            result
        };
        tx.commit().await?;
        Ok(stored)
    }
}

/// Bound review and approval statements to the owning administrative record.
pub(super) fn valid_basis(basis: &str) -> bool {
    const MAX_BASIS_BYTES: usize = 1024;
    !basis.trim().is_empty() && basis.len() <= MAX_BASIS_BYTES
}

/// Resolve the active source-scoped approval and lock it until the caller's
/// transaction commits. Recompilation must match the original environment.
pub(super) async fn active_rule(
    connection: &mut PgConnection,
    rule_id: &str,
    source_id: &str,
) -> Result<CompiledRule, RuleError> {
    let binding = sqlx::query(
        "SELECT rule_name, rule_source, source_digest, compiler_environment
           FROM rule_bindings
          WHERE rule_id = $1 AND source_id = $2 AND revoked_at IS NULL FOR SHARE",
    )
    .bind(rule_id)
    .bind(source_id)
    .fetch_optional(connection)
    .await?
    .ok_or(RuleError::NoApproval)?;
    let rule = declaration_from(
        binding.try_get("rule_source")?,
        binding.try_get("rule_name")?,
    )?;
    if binding.try_get::<&[u8], _>("source_digest")? != rule.source_digest()
        || binding.try_get::<Json<Value>, _>("compiler_environment")?.0 != environment(&rule)
    {
        return Err(RuleError::ChangedEnvironment);
    }
    Ok(rule)
}

/// Resolve an exact retained observation under the requested committed cut.
/// The lock prevents erasure during approval or result publication.
pub(super) async fn observed_subject(
    connection: &mut PgConnection,
    subject: &EventRef,
    through: JournalPosition,
    kind: &str,
) -> Result<Observation, RuleError> {
    let boundary =
        sqlx::query_scalar::<_, i64>("SELECT position FROM journal_cursor WHERE singleton")
            .fetch_one(&mut *connection)
            .await?;
    if through.get() > boundary {
        return Err(RuleError::FuturePosition);
    }
    let Json(event) = sqlx::query_scalar::<_, Json<Observation>>(
        "SELECT observation FROM journal_events
          WHERE source_id = $1 AND event_id = $2 AND position <= $3
            AND observation #>> '{payload,kind}' = $4
            FOR SHARE",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(through.get())
    .bind(kind)
    .fetch_optional(connection)
    .await?
    .ok_or(RuleError::NoSubject)?;
    Ok(event)
}

/// Load the exact named declaration and reject dependencies outside this slice.
fn declaration_from(source: &str, name: &str) -> Result<CompiledRule, RuleError> {
    let rule = compile_source(source)?
        .into_iter()
        .find(|rule| rule.name() == name)
        .ok_or(RuleError::RuleNotFound)?;
    let supported = match rule.subject() {
        "TaskResult" => {
            !rule.requires_resolver()
                && !rule
                    .fields()
                    .any(|field| field == "TaskResult.payload.output")
        }
        "Retrieval" => rule.supports_recall_satisfaction(),
        _ => false,
    };
    if !supported {
        return Err(RuleError::Unsupported);
    }
    Ok(rule)
}

/// Pin every version needed to interpret the approved standalone file.
fn environment(rule: &CompiledRule) -> Value {
    let environment = rule.environment();
    json!({
        "language": environment.language,
        "observation_types": environment.observation_types,
        "primitives": environment.primitives
    })
}
