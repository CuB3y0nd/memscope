//! Persist isolated recall experiments independently of native memory repairs.

use memscope_protocol::context_repair::{
    ContextRepair, ContextRepairDecision, ContextRepairList, ContextRepairRegistration,
    ContextRepairState, RecallPolicy,
};
use memscope_protocol::experiment::RepairChoice;
use memscope_protocol::finding::FindingRef;
use serde_json::Error as JsonError;
use sqlx::{FromRow, postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use super::{ExperimentError, current_finding};
use crate::{Error, Journal, findings::parse_revision};

#[derive(FromRow)]
struct Stored {
    experiment_id: Uuid,
    request_id: String,
    question: String,
    original_answer: String,
    expected_answer: String,
    original_recall: Json<RecallPolicy>,
    repair_recall: Json<RecallPolicy>,
    state: String,
    repaired_answer: Option<String>,
    detail: Option<String>,
}

impl Stored {
    fn publish(self) -> Result<ContextRepair, JsonError> {
        let state = match self.state.as_str() {
            "awaiting_decision" => ContextRepairState::AwaitingDecision,
            "approved" => ContextRepairState::Approved,
            "declined" => ContextRepairState::Declined,
            "running" => ContextRepairState::Running,
            "complete" => ContextRepairState::Complete,
            "failed" => ContextRepairState::Failed,
            _ => {
                return Err(JsonError::io(std::io::Error::other(
                    "invalid context repair state",
                )));
            }
        };
        Ok(ContextRepair {
            experiment_id: self.experiment_id,
            request_id: self.request_id,
            question: self.question,
            original_answer: self.original_answer,
            expected_answer: self.expected_answer,
            original_recall: self.original_recall.0,
            repair_recall: self.repair_recall.0,
            state,
            repaired_answer: self.repaired_answer,
            detail: self.detail,
        })
    }
}

/// Register one exact experiment without replacing an existing decision or result.
///
/// # Errors
/// Rejects a missing or historical Finding and conflicting retained evidence.
pub async fn register(
    origin: &str,
    registration: ContextRepairRegistration,
) -> Result<ContextRepair, ExperimentError> {
    let ContextRepairRegistration {
        finding,
        request_id,
        question,
        original_answer,
        expected_answer,
        original_recall,
        repair_recall,
    } = registration;
    if request_id.is_empty()
        || question.is_empty()
        || original_answer.is_empty()
        || expected_answer.is_empty()
        || original_recall.top_k == 0
        || original_recall.limit == 0
        || repair_recall.top_k == 0
        || repair_recall.limit == 0
        || original_recall == repair_recall
    {
        return Err(ExperimentError::Invalid("invalid context repair input"));
    }
    let revision = parse_revision(&finding.revision)?;
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect(origin)
        .await?;
    let mut tx = pool.begin().await?;
    current_finding(&mut tx, &finding.id, revision).await?;
    let id = Uuid::new_v4();
    sqlx::query(
        "INSERT INTO context_repairs (
            experiment_id, finding_id, finding_revision, request_id, question,
            original_answer, expected_answer, original_recall, repair_recall, state
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'awaiting_decision')
        ON CONFLICT (finding_id, finding_revision, request_id) DO NOTHING",
    )
    .bind(id)
    .bind(finding.id.clone())
    .bind(revision)
    .bind(&request_id)
    .bind(&question)
    .bind(&original_answer)
    .bind(&expected_answer)
    .bind(Json(&original_recall))
    .bind(Json(&repair_recall))
    .execute(&mut *tx)
    .await?;
    let stored = sqlx::query_as::<_, Stored>(
        "SELECT experiment_id, request_id, question, original_answer, expected_answer, original_recall, repair_recall, state, repaired_answer, detail
         FROM context_repairs
         WHERE finding_id = $1 AND finding_revision = $2 AND request_id = $3",
    )
    .bind(finding.id.clone())
    .bind(revision)
    .bind(request_id)
    .fetch_one(&mut *tx)
    .await?;
    if stored.question != question
        || stored.original_answer != original_answer
        || stored.expected_answer != expected_answer
        || stored.original_recall.0 != original_recall
        || stored.repair_recall.0 != repair_recall
    {
        return Err(ExperimentError::Conflict);
    }
    tx.commit().await?;
    Ok(stored.publish()?)
}

/// Read all context experiments under one exact current Finding.
///
/// # Errors
/// Rejects unauthorized reads or a historical Finding.
pub async fn list(
    journal: &Journal,
    token: &str,
    finding: &FindingRef,
) -> Result<ContextRepairList, ExperimentError> {
    journal.authorize_read(token)?;
    let revision = parse_revision(&finding.revision)?;
    let mut tx = journal.pool.begin().await?;
    current_finding(&mut tx, &finding.id, revision).await?;
    let rows = sqlx::query_as::<_, Stored>(
        "SELECT experiment_id, request_id, question, original_answer, expected_answer, original_recall, repair_recall, state, repaired_answer, detail
         FROM context_repairs
         WHERE finding_id = $1 AND finding_revision = $2 ORDER BY created_at, experiment_id",
    )
    .bind(finding.id.clone())
    .bind(revision)
    .fetch_all(&mut *tx)
    .await?;
    Ok(ContextRepairList {
        experiments: rows
            .into_iter()
            .map(Stored::publish)
            .collect::<Result<Vec<_>, _>>()?,
    })
}

/// Apply one operator decision to an offer that has not already been decided.
///
/// # Errors
/// Rejects unavailable decisions, historical Findings and duplicate decisions.
pub async fn decide(
    journal: &Journal,
    token: &str,
    finding: &FindingRef,
    decision: ContextRepairDecision,
) -> Result<(), ExperimentError> {
    journal.authorize_read(token)?;
    if !journal.allow_repair_decisions {
        return Err(Error::Unauthorized.into());
    }
    let revision = parse_revision(&finding.revision)?;
    let state = match decision.decision {
        RepairChoice::Approve => "approved",
        RepairChoice::Decline => "declined",
    };
    let mut tx = journal.pool.begin().await?;
    current_finding(&mut tx, &finding.id, revision).await?;
    let changed = sqlx::query(
        "UPDATE context_repairs SET state = $1, updated_at = clock_timestamp()
         WHERE experiment_id = $2 AND finding_id = $3 AND finding_revision = $4
           AND state = 'awaiting_decision'",
    )
    .bind(state)
    .bind(decision.experiment_id)
    .bind(finding.id.clone())
    .bind(revision)
    .execute(&mut *tx)
    .await?
    .rows_affected();
    if changed != 1 {
        return Err(ExperimentError::Conflict);
    }
    tx.commit().await?;
    Ok(())
}

/// Approve one launch-authorized automatic experiment through the private worker.
///
/// # Errors
/// Rejects an experiment that is missing or has already received a decision.
pub async fn approve(origin: &str, experiment_id: Uuid) -> Result<(), ExperimentError> {
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect(origin)
        .await?;
    let changed = sqlx::query(
        "UPDATE context_repairs SET state = 'approved', updated_at = clock_timestamp()
         WHERE experiment_id = $1 AND state = 'awaiting_decision'",
    )
    .bind(experiment_id)
    .execute(&pool)
    .await?
    .rows_affected();
    if changed != 1 {
        return Err(ExperimentError::Conflict);
    }
    Ok(())
}

/// Claim one approved experiment for the isolated executor exactly once.
///
/// # Errors
/// Rejects an unapproved, running or completed experiment.
pub async fn begin(origin: &str, experiment_id: Uuid) -> Result<ContextRepair, ExperimentError> {
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect(origin)
        .await?;
    let stored = sqlx::query_as::<_, Stored>(
        "UPDATE context_repairs SET state = 'running', updated_at = clock_timestamp()
         WHERE experiment_id = $1 AND state = 'approved'
         RETURNING experiment_id, request_id, question, original_answer, expected_answer, original_recall, repair_recall, state, repaired_answer, detail",
    )
    .bind(experiment_id)
    .fetch_optional(&pool)
    .await?
    .ok_or(ExperimentError::Conflict)?;
    Ok(stored.publish()?)
}

/// Publish the actual isolated result without reopening the experiment.
///
/// # Errors
/// Rejects an attempt that was not running or an invalid terminal state.
pub async fn complete(
    origin: &str,
    experiment_id: Uuid,
    success: bool,
    answer: Option<String>,
    detail: Option<String>,
) -> Result<(), ExperimentError> {
    if success != answer.is_some() || (!success && detail.is_none()) {
        return Err(ExperimentError::Invalid("invalid context repair result"));
    }
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect(origin)
        .await?;
    let changed = sqlx::query(
        "UPDATE context_repairs SET state = $1, repaired_answer = $2, detail = $3,
                updated_at = clock_timestamp()
         WHERE experiment_id = $4 AND state = 'running'",
    )
    .bind(if success { "complete" } else { "failed" })
    .bind(answer)
    .bind(detail)
    .bind(experiment_id)
    .execute(&pool)
    .await?
    .rows_affected();
    if changed != 1 {
        return Err(ExperimentError::Conflict);
    }
    Ok(())
}
