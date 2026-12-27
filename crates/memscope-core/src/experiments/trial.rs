//! Keep private task judgments separate from the reasons a Finding stopped.
//!
//! A review applies to a single submitted pair. Only its fingerprint or
//! bounded rejection feedback enters the origin Journal. The task and both
//! copies' independent criteria must agree before execution can begin.

use memscope_protocol::finding::{FindingRef, InvestigationStop as Stop};
use memscope_protocol::investigation::proposal::{AnalystProposal, PatchEdit};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sqlx::{PgConnection, postgres::PgPoolOptions, types::Json};

use super::{ExperimentAdmission, ExperimentError};
use crate::checks::approved_reference;
use crate::findings::parse_revision;

/// Private decision of the independent reviewer. No prompt, reference text,
/// or explanation from this object is part of the Workbench response.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TaskReview {
    finding: FindingRef,
    round: i16,
    affected_task: String,
    normal_task: String,
    review: Judgment,
}

/// Whether the proposal can proceed or has actionable feedback for one revision.
#[derive(Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TaskReviewDecision {
    /// Admit this exact pair and its independent criteria.
    Accepted,
    /// Reject this proposal and permit one revision.
    Revise,
    /// Reject without another round.
    Rejected,
}

/// The reviewer must positively establish every prerequisite before a trial.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Judgment {
    neutral: bool,
    independent_control: bool,
    supported: bool,
    revisable: bool,
    basis: String,
    state_reference: String,
    affected_expectation: String,
    normal_expectation: String,
}

const CRITERIA_PREFIX: &str = "MemScope repair criteria\n";

#[derive(Deserialize)]
struct ConcernCriterion {
    concern: usize,
    quote: String,
    requirement: String,
}

#[derive(Deserialize)]
struct ConcernCriteria {
    overall: String,
    source: String,
    parts: Vec<ConcernCriterion>,
}

fn covers_concerns(text: &str, keys: &[usize]) -> bool {
    let Some(encoded) = text.strip_prefix(CRITERIA_PREFIX) else {
        return keys.is_empty();
    };
    let Ok(criteria) = serde_json::from_str::<ConcernCriteria>(encoded) else {
        return false;
    };
    !keys.is_empty()
        && !criteria.overall.trim().is_empty()
        && !criteria.source.trim().is_empty()
        && criteria
            .parts
            .iter()
            .map(|part| part.concern)
            .eq(keys.iter().copied())
        && criteria.parts.iter().enumerate().all(|(index, part)| {
            !part.requirement.trim().is_empty()
                && !part.quote.trim().is_empty()
                && criteria.source.contains(&part.quote)
                && criteria.parts[..index].iter().all(|other| {
                    !part.requirement.eq_ignore_ascii_case(&other.requirement)
                        && part.quote != other.quote
                })
        })
}

impl Judgment {
    /// Preserve each independent objection instead of masking it with the first.
    fn objections(&self) -> Vec<Stop> {
        let mut reasons = Vec::new();
        if !self.neutral {
            reasons.push(Stop::LeadingQuestion);
        }
        if !self.supported {
            reasons.push(Stop::UnsupportedTask);
        }
        if !self.independent_control {
            reasons.push(Stop::MissingControl);
        }
        if reasons.is_empty()
            && [
                &self.basis,
                &self.state_reference,
                &self.affected_expectation,
                &self.normal_expectation,
            ]
            .iter()
            .any(|value| value.trim().is_empty())
        {
            reasons.push(Stop::TaskReviewInconclusive);
        }
        reasons
    }
}

impl TaskReview {
    /// Retain one independent review after checking the worker receipt and
    /// the immutable proposal. A rejected plan cannot acquire an experiment.
    ///
    /// # Errors
    /// Rejects incomplete dispatch, a changed question, or an unrelated Finding.
    pub async fn record(&self, origin: &str) -> Result<TaskReviewDecision, ExperimentError> {
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(origin)
            .await?;
        let mut tx = pool.begin().await?;
        let version = parse_revision(&self.finding.revision)?;
        super::current_finding(&mut tx, &self.finding.id, version).await?;
        let mut reasons = self.review.objections();
        if reasons.is_empty() {
            let Json(proposal) = sqlx::query_scalar::<_, Json<AnalystProposal>>(
                "SELECT proposal FROM finding_proposals WHERE finding_revision=$1 AND round=$2",
            )
            .bind(version)
            .bind(self.round)
            .fetch_optional(&mut *tx)
            .await?
            .ok_or(ExperimentError::Conflict)?;
            let keys = proposal.covered_concerns();
            if !covers_concerns(&self.review.state_reference, &keys)
                || !covers_concerns(&self.review.affected_expectation, &keys)
            {
                reasons.push(Stop::UnsupportedTask);
            }
        }
        let accepted = reasons.is_empty();
        let feedback = self.review.basis.trim();
        let feedback = (!accepted
            && self.round == 1
            && self.review.revisable
            && !feedback.is_empty()
            && feedback.len() <= 512
            && !feedback.contains('\0'))
        .then_some(feedback);
        let digest = accepted
            .then(|| {
                super::fingerprint(&[
                    vec![&self.review.state_reference],
                    vec![&self.affected_task, &self.review.affected_expectation],
                    vec![&self.normal_task, &self.review.normal_expectation],
                ])
            })
            .transpose()?;
        let row = sqlx::query(
            "INSERT INTO finding_task_reviews (finding_revision, round, attempt_id, criteria_digest, rejected, feedback)
             SELECT p.finding_revision, p.round, r.attempt_id, $4, $5, $7
             FROM finding_proposals p JOIN reserved_work w ON w.identity = p.finding_revision::text
               AND w.round = p.round
             JOIN finding_investigations i ON i.finding_revision = p.finding_revision
             JOIN work_receipts r ON r.attempt_id = w.attempt_id
             WHERE p.finding_revision = $1 AND p.round = $6 AND p.proposal ->> 'affected_task' = $2
               AND p.proposal ->> 'normal_task' = $3 AND p.proposal ->> 'replacement' IS NOT NULL
               AND i.interrupted_at IS NULL AND w.purpose = 'probe_review' AND r.final AND r.dispatched_at IS NOT NULL
               AND r.receipt ->> 'outcome' = 'completed'
             ON CONFLICT DO NOTHING",
        )
        .bind(version)
        .bind(&self.affected_task)
        .bind(&self.normal_task)
        .bind(digest.as_ref().map(<[u8; 32]>::as_slice))
        .bind((!accepted).then_some(Json(reasons)))
        .bind(self.round)
        .bind(feedback)
        .execute(&mut *tx).await?;
        if row.rows_affected() != 1 {
            return Err(ExperimentError::Conflict);
        }
        tx.commit().await?;
        Ok(if accepted {
            TaskReviewDecision::Accepted
        } else if feedback.is_some() {
            TaskReviewDecision::Revise
        } else {
            TaskReviewDecision::Rejected
        })
    }
}

/// Require both reviewed questions and all three frozen references for an
/// enrolled repair. The application supplies the task pointer, not Core.
pub(super) async fn bind_review(
    origin: &mut PgConnection,
    control: &mut PgConnection,
    version: i64,
    admission: &ExperimentAdmission,
    definitions: &impl Serialize,
    pointer: Option<&str>,
) -> Result<(), ExperimentError> {
    let requires_review: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT FROM public_finding_revisions f
         JOIN enabled_reviews e ON e.approval_id = f.result #>> '{check,id}'
         WHERE f.revision = $1 AND f.current)
         OR EXISTS(SELECT FROM finding_proposals WHERE finding_revision = $1)",
    )
    .bind(version)
    .fetch_one(&mut *origin)
    .await?;
    if !requires_review {
        return Ok(());
    }
    let pointer =
        pointer
            .filter(|value| value.starts_with('/'))
            .ok_or(ExperimentError::Invalid(
                "reviewed tasks require an explicit input pointer",
            ))?;
    let arm = &admission.plan.control;
    let normal = arm
        .regression
        .as_ref()
        .ok_or(ExperimentError::Invalid("missing normal task"))?;
    let mut inputs = Vec::with_capacity(3);
    for slot in [&arm.state, &arm.behavior, &normal.behavior] {
        inputs.push(
            approved_reference(control, &slot.check, &slot.reference, false)
                .await?
                .texts,
        );
    }
    for (task, material) in [(&arm.task, &inputs[1]), (&normal.task, &inputs[2])] {
        let value = Value::Object(task.clone());
        let question = value.pointer(pointer).and_then(Value::as_str);
        if question.is_none() || question != material.first().map(String::as_str) {
            return Err(ExperimentError::Invalid(
                "task differs from independent review",
            ));
        }
    }
    let digest = super::fingerprint(&inputs)?;
    super::attempts::admit(origin, version, admission, definitions, &digest).await?;
    Ok(())
}

/// The independently observed post-state must match the proposed replacement.
/// An unrelated manual plan cannot publish over a prepared Analyst proposal.
pub(super) async fn verify_edit(
    origin: &mut PgConnection,
    version: i64,
    experiment: uuid::Uuid,
    replacement: &str,
) -> Result<Vec<PatchEdit>, ExperimentError> {
    let edits: Option<Json<Vec<PatchEdit>>> = sqlx::query_scalar(
        "SELECT CASE WHEN NOT EXISTS (SELECT FROM finding_proposals WHERE finding_revision = $1)
            AND NOT EXISTS (
                SELECT FROM public_finding_revisions f
                JOIN enabled_reviews e ON e.approval_id = f.result #>> '{check,id}'
                WHERE f.revision = $1
            ) THEN '[]'::jsonb ELSE (
           SELECT COALESCE(p.proposal->'edits', '[]'::jsonb)
           FROM finding_proposals p JOIN finding_experiment_attempts t USING (finding_revision, round)
           JOIN finding_investigations i ON i.finding_revision = p.finding_revision
           WHERE p.finding_revision = $1
             AND p.proposal ->> 'replacement' = $2
             AND t.experiment_id = $3
             AND t.stops IS NULL AND i.interrupted_at IS NULL
             AND EXISTS (SELECT FROM reserved_work w JOIN work_receipts r USING(attempt_id)
                 WHERE w.identity = $3::text AND w.purpose = 'verification' AND w.round = 1
                   AND r.dispatched_at IS NOT NULL AND r.final
                   AND r.receipt->>'outcome' = 'completed')
           FOR SHARE OF t, i
         ) END",
    )
    .bind(version)
    .bind(replacement)
    .bind(experiment)
    .fetch_one(origin)
    .await?;
    edits
        .map(|Json(edits)| edits)
        .ok_or(ExperimentError::Invalid(
            "the observed edit differs from the reviewed proposal",
        ))
}

/// Record a local execution interruption without importing errors or fabricating
/// a model outcome. A settled verdict always takes precedence in the reader.
///
/// # Errors
/// Requires the approved supervisor and an active, enrolled investigation.
pub async fn interrupt(origin: &str, finding: &FindingRef) -> Result<(), ExperimentError> {
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect(origin)
        .await?;
    let mut tx = pool.begin().await?;
    let row = sqlx::query(
        "UPDATE finding_investigations i SET interrupted_at = clock_timestamp()
         FROM public_finding_revisions f JOIN enabled_reviews e ON e.approval_id = f.result #>> '{check,id}'
         WHERE i.finding_revision = f.revision AND f.current AND f.finding_id = $1
           AND f.revision::text = $2 AND i.interrupted_at IS NULL",
    ).bind(&finding.id).bind(&finding.revision).execute(&mut *tx).await?;
    if row.rows_affected() != 1 {
        return Err(ExperimentError::NotFound);
    }
    sqlx::query(
        "UPDATE finding_experiment_attempts t SET stops=$2
         WHERE t.finding_revision=$1 AND t.stops IS NULL
           AND NOT EXISTS (
               SELECT FROM finding_experiments x WHERE x.experiment_id=t.experiment_id
           )",
    )
    .bind(parse_revision(&finding.revision)?)
    .bind(Json(vec![Stop::Interrupted]))
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    Ok(())
}
