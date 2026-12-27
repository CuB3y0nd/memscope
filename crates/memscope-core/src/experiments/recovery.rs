//! Select only the observations explicitly approved for a public repair review.

use memscope_protocol::experiment::{ComparedAnswers, RecoveryEvidence};
use memscope_protocol::finding::InvestigationStop as Stop;
use memscope_protocol::investigation::evidence::RepairFeedback;
use serde_json::Value;
use sqlx::PgConnection;

use super::{ArmVerification, CheckEvidence, ExperimentError, JournalAdmission, evidence};
use crate::checks::correlated_start;
use crate::evidence::content::task_output;

/// Keep each exact published value bounded without altering the captured data.
const MAX_PUBLISHED_TEXT_BYTES: usize = 8192;
const MAX_FEEDBACK_ANSWER_BYTES: usize = 4096;
const MAX_CAPTURED_ANSWER_BYTES: usize = 64 * 1024;

/// The private read snapshot and the previously verified result for one copy.
pub(super) struct RecoveryArm<'a> {
    pub(super) connection: &'a mut PgConnection,
    pub(super) scope: &'a JournalAdmission,
    pub(super) verified: &'a ArmVerification,
}

/// Project selected actual entry text and terminal output for both checked tasks.
/// No other fields from the captured input, output, or independent checks travel
/// with this immutable publication. A missing or oversized value blocks it.
pub(super) async fn public_evidence(
    mut control: RecoveryArm<'_>,
    mut treatment: RecoveryArm<'_>,
    original_memory: &str,
    replacement_memory: &str,
    task_text_at: &str,
) -> Result<RecoveryEvidence, ExperimentError> {
    if !task_text_at.starts_with('/') {
        return Err(ExperimentError::Invalid(
            "the published task text needs an explicit JSON pointer",
        ));
    }
    let original_memory = publishable_text(Some(original_memory))?.to_owned();
    let replacement_memory = publishable_text(Some(replacement_memory))?.to_owned();
    let affected = paired_answers(&mut control, &mut treatment, task_text_at, false).await?;
    let normal = paired_answers(&mut control, &mut treatment, task_text_at, true).await?;
    Ok(RecoveryEvidence {
        original_memory,
        replacement_memory,
        edits: Vec::new(),
        affected,
        normal,
    })
}

/// Use just the evaluated treatment fields needed to revise a proven failure.
pub(super) async fn rejected_feedback(
    mut treatment: RecoveryArm<'_>,
    plan: &super::ArmPlan,
    replacement: &str,
    pointer: &str,
    reasons: &[Stop],
) -> Result<RepairFeedback, ExperimentError> {
    let frozen_question = |task: &serde_json::Map<String, Value>| {
        let input = Value::Object(task.clone());
        publishable_text(input.pointer(pointer).and_then(Value::as_str)).map(str::to_owned)
    };
    let normal = plan.regression.as_ref().ok_or(ExperimentError::NotFound)?;
    let affected_task = frozen_question(&plan.task)?;
    let normal_task = frozen_question(&normal.task)?;
    let affected_answer = if reasons.contains(&Stop::AnswerNotFixed) {
        Some(feedback_answer(&mut treatment, false).await?)
    } else {
        None
    };
    let normal_answer = if reasons.contains(&Stop::Regression) {
        Some(feedback_answer(&mut treatment, true).await?)
    } else {
        None
    };
    Ok(RepairFeedback {
        affected_task,
        normal_task,
        replacement: replacement.to_owned(),
        covered_concerns: Vec::new(),
        affected_answer,
        normal_answer,
        reasons: reasons.to_vec(),
    })
}

async fn feedback_answer(
    arm: &mut RecoveryArm<'_>,
    normal: bool,
) -> Result<String, ExperimentError> {
    let check = if normal {
        &arm.verified
            .regression
            .as_ref()
            .ok_or(ExperimentError::NotFound)?
            .behavior
    } else {
        &arm.verified.behavior
    };
    let answer = terminal_text(arm.connection, arm.scope, check, MAX_CAPTURED_ANSWER_BYTES).await?;
    if answer.len() <= MAX_FEEDBACK_ANSWER_BYTES {
        return Ok(answer);
    }
    // Keep both answer boundaries and make the omitted middle explicit.
    const MARKER: &str = "\n[…]\n";
    let half = (MAX_FEEDBACK_ANSWER_BYTES - MARKER.len()) / 2;
    let first = answer.floor_char_boundary(half);
    let last = answer.ceil_char_boundary(answer.len() - half);
    Ok(format!("{}{MARKER}{}", &answer[..first], &answer[last..]))
}

async fn paired_answers(
    control: &mut RecoveryArm<'_>,
    treatment: &mut RecoveryArm<'_>,
    task_text_at: &str,
    normal: bool,
) -> Result<ComparedAnswers, ExperimentError> {
    let (task, original) = observed_answer(control, task_text_at, normal).await?;
    let (corrected_task, corrected) = observed_answer(treatment, task_text_at, normal).await?;
    if task != corrected_task {
        return Err(ExperimentError::Invalid(
            "the approved task text differs between the observed copies",
        ));
    }
    Ok(ComparedAnswers {
        task,
        original,
        corrected,
    })
}

async fn observed_answer(
    arm: &mut RecoveryArm<'_>,
    task_text_at: &str,
    normal: bool,
) -> Result<(String, String), ExperimentError> {
    let check = if normal {
        &arm.verified
            .regression
            .as_ref()
            .ok_or(ExperimentError::NotFound)?
            .behavior
    } else {
        &arm.verified.behavior
    };
    let start = correlated_start(
        arm.connection,
        &check.subject,
        arm.scope.through.get(),
        check.through.get(),
        false,
    )
    .await?
    .ok_or(ExperimentError::Invalid(
        "the reviewed task entry is unavailable",
    ))?;
    let input = Value::Object(start.input.0);
    let task = publishable_text(input.pointer(task_text_at).and_then(Value::as_str))?.to_owned();
    let answer = terminal_text(arm.connection, arm.scope, check, MAX_PUBLISHED_TEXT_BYTES).await?;
    Ok((task, answer))
}

/// Read only text from the owner field of the exact evaluated terminal event.
/// Resolve a verified bounded content object when the body arrived separately.
async fn terminal_text(
    tx: &mut PgConnection,
    scope: &JournalAdmission,
    check: &CheckEvidence,
    limit: usize,
) -> Result<String, ExperimentError> {
    let (_, event) = evidence::observation(tx, &check.subject, check, scope).await?;
    let output = &event["payload"]["output"];
    let text = if output.is_null() {
        task_output(tx, &check.subject, i64::try_from(limit).unwrap_or(i64::MAX)).await?
    } else {
        output.as_str().map(str::to_owned)
    };
    text.filter(|value| !value.trim().is_empty() && value.len() <= limit)
        .ok_or(ExperimentError::Invalid(
            "the selected answer is unavailable or oversized",
        ))
}

fn publishable_text(text: Option<&str>) -> Result<&str, ExperimentError> {
    text.filter(|text| !text.trim().is_empty() && text.len() <= MAX_PUBLISHED_TEXT_BYTES)
        .ok_or(ExperimentError::Invalid(
            "the selected published text is unavailable or exceeds the publication limit",
        ))
}
