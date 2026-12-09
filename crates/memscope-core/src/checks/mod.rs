//! Local administrative checks of independently approved business facts.

mod current_fact;

pub use current_fact::{CurrentFactSpecification, FactReference};

use jiff::Timestamp;
use memscope_protocol::{Observation, ObservationEvent};
use serde::Serialize;
use sqlx::PgConnection;
use sqlx::postgres::PgPoolOptions;
use sqlx::types::Json;

use crate::{Error, local_database_options, valid_event_id};

/// Failure to resolve or record a local independent check.
#[derive(Debug, thiserror::Error)]
pub enum CheckError {
    /// The approved specification has an invalid field or effective interval.
    #[error("invalid current fact specification")]
    InvalidSpecification,
    /// An explicitly supplied task identity or business time is invalid.
    #[error("invalid task ID or business timestamp")]
    InvalidSubject,
    /// The selected database is outside the local administrator's interface.
    #[error("current fact checks require a local Journal database")]
    NonLocalDatabase,
    /// The specification's source is not the registered Execution Hook.
    #[error("the specification must name the registered Execution Hook")]
    UnauthorizedSource,
    /// The approved identity and version already refer to different input.
    #[error("the specification version already has a different definition")]
    SpecificationConflict,
    /// This scoped task has no observations to check.
    #[error("the recorded task was not found")]
    RunNotFound,
    /// The Journal could not resolve or save the local check.
    #[error(transparent)]
    Journal(#[from] Error),
}

/// Independent comparison outcome for a specific structured claim.
#[derive(Clone, Copy, Debug, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckOutcome {
    /// The claim agrees with the effective and applicable fact.
    Satisfied,
    /// The claim disagrees with the effective and applicable fact.
    Violated,
    /// Required evidence or its applicability could not be established.
    Inconclusive,
}

/// Exact approved rule and checker versions used for a comparison.
#[derive(Serialize)]
pub struct RuleReference {
    /// Identity of the immutable Memory Specification.
    pub specification_id: String,
    /// Version of the approved specification and rule definition.
    pub specification_version: u32,
    /// Registered rule identity within the specification.
    pub rule_id: String,
    /// Checker name in the Core registry.
    pub checker: &'static str,
    /// Version of the deterministic comparison behavior.
    pub checker_version: u32,
}

/// An immutable observation resolved within the recorded subject's source.
#[derive(Serialize)]
pub struct CheckObservation {
    /// Registered Execution Hook identity.
    pub source_id: String,
    /// Source-local event UUID.
    pub event_id: String,
    /// Journal position as a decimal string.
    pub position: String,
    /// Whether this reference is the terminal task result.
    pub task_result: bool,
}

/// The actually selected evidence and independently approved input.
#[derive(Serialize)]
pub struct CheckEvidence {
    /// Terminal result, or a known task observation when the result is missing.
    pub observation: CheckObservation,
    /// Effective fact used to compare a complete supported claim.
    pub fact: Option<FactReference>,
}

/// Coverage of the approved claim at the fixed Journal boundary.
#[derive(Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ClaimCoverage {
    /// The check resolved a completed inline claim and the applicable fact.
    Complete,
    /// The check lacked a required claim or applicability input.
    Incomplete,
}

/// A persisted independent verdict tied to its original inputs and boundary.
#[derive(Serialize)]
pub struct CheckResult {
    /// New immutable identifier of this evaluation.
    pub id: String,
    /// Approved rule, specification version, and checker version.
    pub rule: RuleReference,
    /// Source-local task identity for the checked claim.
    pub run_id: String,
    /// Applicable time, supplied as an explicit business timestamp.
    pub as_of: Option<String>,
    /// When this check was evaluated.
    pub evaluated_at: String,
    /// Inclusive Journal knowledge boundary as a decimal string.
    pub journal_position: String,
    /// References to the task observation and the independent fact, if used.
    pub evidence: CheckEvidence,
    /// Whether the rule had enough evidence to evaluate this specific claim.
    pub coverage: ClaimCoverage,
    /// Verdict for the structured claim independently of task success.
    pub outcome: CheckOutcome,
    /// Reason for the verdict, including unavailable evidence.
    pub explanation: &'static str,
}

/// Evaluate a local specification and append an immutable Check Result.
///
/// The operator supplies local administrative database access. The rule scopes
/// the task to the registered Execution Hook. Task evidence is fixed at the
/// cursor position read in this transaction. The check concerns the recorded
/// claim and its effective fact.
/// # Errors
/// Returns an error for invalid inputs, a nonlocal database, an unregistered
/// source, a conflicting specification version, or a missing scoped task.
/// Journal failures leave the specification and result uncommitted.
pub async fn check_current_fact(
    database_url: &str,
    specification: CurrentFactSpecification,
    run_id: &str,
    as_of: Option<&str>,
) -> Result<CheckResult, CheckError> {
    let approved = current_fact::validate(&specification)?;
    let as_of = as_of
        .map(|value| current_fact::parse_timestamp(value).ok_or(CheckError::InvalidSubject))
        .transpose()?;
    if !valid_event_id(run_id) {
        return Err(CheckError::InvalidSubject);
    }
    let options = local_database_options(database_url)?.ok_or(CheckError::NonLocalDatabase)?;
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect_with(options)
        .await
        .map_err(Error::from)?;
    let mut transaction = pool.begin().await.map_err(Error::from)?;
    let execution_source: Option<String> =
        sqlx::query_scalar("SELECT source_id FROM journal_sources WHERE kind = 'execution'")
            .fetch_optional(&mut *transaction)
            .await
            .map_err(Error::from)?;
    if execution_source.as_deref() != Some(&specification.source_id) {
        return Err(CheckError::UnauthorizedSource);
    }

    // The cursor advances with each committed observation. Only rows at or
    // before this committed position may enter the check's evidence.
    let through: i64 = sqlx::query_scalar("SELECT position FROM journal_cursor")
        .fetch_one(&mut *transaction)
        .await
        .map_err(Error::from)?;
    let (position, Json(observation)) =
        read_subject(&mut transaction, &specification.source_id, run_id, through).await?;
    register_specification(&mut transaction, &specification).await?;
    let verdict = approved.evaluate(&observation.payload, as_of);
    let result = CheckResult {
        id: uuid::Builder::from_random_bytes(rand::random())
            .into_uuid()
            .to_string(),
        rule: RuleReference {
            specification_id: specification.id,
            specification_version: specification.version,
            rule_id: specification.rule_id,
            checker: "current_fact",
            checker_version: 1,
        },
        run_id: run_id.into(),
        as_of: as_of.map(|value| value.to_string()),
        evaluated_at: Timestamp::now().to_string(),
        journal_position: through.to_string(),
        evidence: CheckEvidence {
            observation: CheckObservation {
                source_id: specification.source_id,
                event_id: observation.event_id,
                position: position.to_string(),
                task_result: matches!(observation.payload, ObservationEvent::TaskResult { .. }),
            },
            fact: verdict.used_fact.then_some(specification.fact.reference),
        },
        coverage: if verdict.used_fact {
            ClaimCoverage::Complete
        } else {
            ClaimCoverage::Incomplete
        },
        outcome: verdict.outcome,
        explanation: verdict.explanation,
    };
    sqlx::query(
        "INSERT INTO check_results (id, source_id, event_id, specification_id,
                                    specification_version, rule_id, record)
         VALUES ($1, $2, $3, $4, $5, $6, $7)",
    )
    .bind(&result.id)
    .bind(&result.evidence.observation.source_id)
    .bind(&result.evidence.observation.event_id)
    .bind(&result.rule.specification_id)
    .bind(i64::from(result.rule.specification_version))
    .bind(&result.rule.rule_id)
    .bind(Json(&result))
    .execute(&mut *transaction)
    .await
    .map_err(Error::from)?;
    transaction.commit().await.map_err(Error::from)?;
    Ok(result)
}

/// Prefer the terminal result, with a known task boundary as the absence witness.
async fn read_subject(
    transaction: &mut PgConnection,
    source: &str,
    run_id: &str,
    through: i64,
) -> Result<(i64, Json<Observation>), CheckError> {
    sqlx::query_as(
        "SELECT position, observation FROM journal_events
         WHERE source_id = $1 AND run_id = $2 AND position <= $3
           AND (observation #>> '{payload,kind}') IN ('task_started', 'context_use', 'task_result')
         ORDER BY ((observation #>> '{payload,kind}') = 'task_result') DESC, position ASC
         LIMIT 1",
    )
    .bind(source)
    .bind(run_id)
    .bind(through)
    .fetch_optional(transaction)
    .await
    .map_err(Error::from)?
    .ok_or(CheckError::RunNotFound)
}

/// Register an immutable definition or verify an identical existing version.
async fn register_specification(
    transaction: &mut PgConnection,
    specification: &CurrentFactSpecification,
) -> Result<(), CheckError> {
    let version = i64::from(specification.version);
    let definition = serde_json::to_value(specification).map_err(Error::from)?;
    sqlx::query(
        "INSERT INTO current_fact_specifications (id, version, rule_id, source_id, definition)
         VALUES ($1, $2, $3, $4, $5) ON CONFLICT (id, version, rule_id) DO NOTHING",
    )
    .bind(&specification.id)
    .bind(version)
    .bind(&specification.rule_id)
    .bind(&specification.source_id)
    .bind(Json(&definition))
    .execute(&mut *transaction)
    .await
    .map_err(Error::from)?;
    let identical: bool = sqlx::query_scalar(
        "SELECT definition = $4 FROM current_fact_specifications
         WHERE id = $1 AND version = $2 AND rule_id = $3",
    )
    .bind(&specification.id)
    .bind(version)
    .bind(&specification.rule_id)
    .bind(Json(&definition))
    .fetch_one(transaction)
    .await
    .map_err(Error::from)?;
    if !identical {
        return Err(CheckError::SpecificationConflict);
    }
    Ok(())
}
