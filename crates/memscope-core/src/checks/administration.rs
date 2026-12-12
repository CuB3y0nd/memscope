//! Local approval, revocation and evaluation using the Journal owner connection.

use memscope_protocol::{CheckResult, EventRef, JournalPosition, Observation, ObservationEvent};
use memscope_spec::{CompiledRule, SourceError, compile_source};
use serde_json::{Value, json};
use sqlx::postgres::PgPoolOptions;
use sqlx::types::Json;
use sqlx::{PgPool, Row};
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
    /// The approval lacks a basis or a registered Execution Hook.
    #[error("approval requires a registered Execution Hook and a bounded basis")]
    InvalidApproval,
    /// The deterministic Selected check cannot resolve this declaration.
    #[error("only stand-alone TaskResult checks without external inputs are supported")]
    Unsupported,
    /// The binding is absent, revoked, or has a different source scope.
    #[error("no active approval for the selected source")]
    NoApproval,
    /// Compiling against a changed environment requires renewed approval.
    #[error("approval does not match this compiler environment")]
    ChangedEnvironment,
    /// The original subject is missing, a different kind, or beyond the cut.
    #[error("no recorded TaskResult at the requested position")]
    NoSubject,
    /// The supplied cut is ahead of the Journal.
    #[error("knowledge boundary is ahead of the Journal")]
    FuturePosition,
    /// A check already owns this logical subject at a different cut.
    #[error("the subject was already checked at a different position")]
    AlreadySelected,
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
    pool: PgPool,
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

    /// Approve one frozen deterministic TaskResult declaration for a real source.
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
        const MAX_BASIS_BYTES: usize = 1024;
        if basis.trim().is_empty() || basis.len() > MAX_BASIS_BYTES {
            return Err(RuleError::InvalidApproval);
        }
        let rule = declaration_from(source, declaration)?;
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
               FROM journal_sources WHERE kind = 'execution' AND source_id = $8",
        )
        .bind(&rule_id)
        .bind(declaration)
        .bind(source)
        .bind(rule.source_digest().as_slice())
        .bind(Json(environment(&rule)))
        .bind(basis)
        .bind(through)
        .bind(source_id)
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
        let binding = sqlx::query(
            "SELECT rule_name, rule_source, source_digest, compiler_environment, approval_basis
               FROM rule_bindings
              WHERE rule_id = $1 AND source_id = $2 AND revoked_at IS NULL FOR SHARE",
        )
        .bind(rule_id)
        .bind(&subject.source_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(RuleError::NoApproval)?;
        let boundary =
            sqlx::query_scalar::<_, i64>("SELECT position FROM journal_cursor WHERE singleton")
                .fetch_one(&mut *tx)
                .await?;
        if through.get() > boundary {
            return Err(RuleError::FuturePosition);
        }
        let Json(event) = sqlx::query_scalar::<_, Json<Observation>>(
            "SELECT observation FROM journal_events
              WHERE source_id = $1 AND event_id = $2 AND position <= $3
                AND observation #>> '{payload,kind}' = 'task_result'
                FOR SHARE",
        )
        .bind(&subject.source_id)
        .bind(&subject.event_id)
        .bind(through.get())
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(RuleError::NoSubject)?;
        let rule_name: String = binding.try_get("rule_name")?;
        let rule = declaration_from(binding.try_get("rule_source")?, &rule_name)?;
        if binding.try_get::<&[u8], _>("source_digest")? != rule.source_digest()
            || binding.try_get::<Json<Value>, _>("compiler_environment")?.0 != environment(&rule)
        {
            return Err(RuleError::ChangedEnvironment);
        }
        let ObservationEvent::TaskResult { outcome, .. } = event.payload else {
            return Err(RuleError::NoSubject);
        };
        let evaluation = rule.evaluate(Some((&subject.source_id, &event)), None)?;
        let result = CheckResult {
            check_id: Uuid::new_v4().to_string(),
            rule_id: rule_id.to_owned(),
            rule_name,
            approval_basis: binding.try_get("approval_basis")?,
            subject,
            through,
            checked_at: jiff::Timestamp::now().to_string(),
            observed_outcome: outcome,
            observed_sequence: event
                .sequence
                .filter(|_| rule.fields().any(|field| field == "TaskResult.sequence")),
            outcome: evaluation.outcome,
            requirements: evaluation.requirements,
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

/// Load the exact named declaration and reject dependencies outside this slice.
fn declaration_from(source: &str, name: &str) -> Result<CompiledRule, RuleError> {
    let rule = compile_source(source)?
        .into_iter()
        .find(|rule| rule.name() == name)
        .ok_or(RuleError::RuleNotFound)?;
    if rule.requires_resolver()
        || rule
            .fields()
            .any(|field| field == "TaskResult.payload.output")
    {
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
