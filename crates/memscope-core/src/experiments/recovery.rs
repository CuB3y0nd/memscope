//! Select only the observations explicitly approved for a public repair review.

use memscope_protocol::check::review::AnswerGap;
use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::{AnswerInput, AnswerReview, ComparedAnswers, RecoveryEvidence};
use memscope_protocol::finding::{InvestigationStop as Stop, StateGap};
use memscope_protocol::investigation::evidence::{RepairCompanion, RepairFeedback};
use serde_json::Value;
use sqlx::{PgConnection, types::Json};

use super::{
    ArmVerification, CheckEvidence, ExperimentError, JournalAdmission, evidence,
    mutation::SubmittedRequest, review_sources,
};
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

/// Read only the proposed public citation from the bound edited-state review.
/// The caller must still match it to the actual single-record edit.
pub(super) async fn proposed_state_gap(
    treatment: &mut PgConnection,
    attempt: &CheckEvidence,
) -> Result<Option<StateGap>, ExperimentError> {
    let gap: Option<Json<StateGap>> = sqlx::query_scalar(
        "SELECT proof #> '{verification,state_gap}' FROM check_attempts
         WHERE attempt_id = $1 AND result->>'outcome' = 'inconclusive'",
    )
    .bind(&attempt.check_id)
    .fetch_optional(treatment)
    .await?
    .flatten();
    Ok(gap.map(|Json(gap)| gap))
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
        related_changes: Vec::new(),
        affected,
        normal,
        answer_trace: None,
    })
}

/// Keep a reviewer-selected answer passage and matched input wording. Read from
/// the already verified arm. No private prompts, grading criteria or basis travel.
pub(super) async fn answer_input(
    tx: &mut PgConnection,
    request: &SubmittedRequest,
    check: &CheckEvidence,
    native_ids: &[&str],
    answer: &str,
) -> Result<Option<AnswerInput>, ExperimentError> {
    let Some(mut input) = request.released_input(tx, native_ids).await? else {
        return Ok(None);
    };
    let note: Option<Json<AnswerGap>> = sqlx::query_scalar(
        "SELECT proof #> '{verification,answer_gap}' FROM check_attempts
         WHERE attempt_id = $1 AND result ->> 'outcome' = 'violated'
           AND proof ->> 'method' = 'independent_review'",
    )
    .bind(&check.check_id)
    .fetch_optional(tx)
    .await?
    .flatten();
    if let Some(Json(note)) = note {
        attach_answer_review(&mut input, answer, note);
    }
    Ok(Some(input))
}

fn attach_answer_review(input: &mut AnswerInput, answer: &str, note: AnswerGap) {
    if !exact_excerpt(answer, &note.excerpt, 240) {
        return;
    }
    if let Some(cue) = note.input_cue
        && cue.len() >= 8
        && exact_excerpt(&note.excerpt, &cue, 96)
    {
        let mut matching = input
            .submitted
            .iter_mut()
            .filter(|slot| slot.text.contains(&cue));
        if let Some(slot) = matching.next()
            && matching.next().is_none()
            && exact_excerpt(&slot.text, &cue, 96)
        {
            slot.shared_excerpt = Some(cue);
        }
    }
    input.review = Some(AnswerReview {
        kind: note.kind,
        excerpt: note.excerpt,
    });
}

fn exact_excerpt(text: &str, excerpt: &str, maximum: usize) -> bool {
    excerpt.len() <= maximum
        && !excerpt.trim().is_empty()
        && !excerpt.chars().any(char::is_control)
        && text
            .find(excerpt)
            .is_some_and(|at| text.rfind(excerpt) == Some(at))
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
        related_memories: Vec::new(),
    })
}

/// Trace unchanged submitted companions back to their exact original writes.
/// Return references only. A revision can read one field through its grant.
pub(super) async fn companions(
    origin: &mut PgConnection,
    readback: &EventRef,
    control: (&mut PgConnection, &SubmittedRequest),
    treatment: (&mut PgConnection, &SubmittedRequest),
    edited: &str,
) -> Result<Vec<RepairCompanion>, ExperimentError> {
    let before = control.1.companions(control.0, edited).await?;
    let mut after = treatment.1.companions(treatment.0, edited).await?;
    after.retain(|slot| {
        before
            .iter()
            .any(|previous| slot.native_id == previous.native_id && slot.body == previous.body)
    });
    let mut originals = review_sources::for_baseline_writes(
        origin,
        readback,
        after
            .iter()
            .map(|slot| (slot.native_id.as_str(), slot.body.as_str())),
    )
    .await?;
    Ok(after
        .into_iter()
        .filter_map(|slot| {
            let index = originals
                .iter()
                .position(|item| item.native_id == slot.native_id)?;
            let write = originals.swap_remove(index).write;
            Some(RepairCompanion {
                recall_position: slot.recall_position,
                write,
            })
        })
        .collect())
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

pub(super) fn publishable_text(text: Option<&str>) -> Result<&str, ExperimentError> {
    text.filter(|text| !text.trim().is_empty() && text.len() <= MAX_PUBLISHED_TEXT_BYTES)
        .ok_or(ExperimentError::Invalid(
            "the selected published text is unavailable or exceeds the publication limit",
        ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use memscope_protocol::check::review::AnswerIssue;
    use memscope_protocol::experiment::SubmittedMemory;

    #[test]
    fn publishes_only_literal_and_unambiguous_links_between_answer_and_input() {
        let answer = "The June review confirmed hosting.";
        let memory = |rank, text: &str| SubmittedMemory {
            recall_position: rank,
            text: text.into(),
            edited: rank == 0,
            shared_excerpt: None,
        };
        let mut input = AnswerInput {
            retrieved: 3,
            submitted: vec![
                memory(0, "The location was still provisional."),
                memory(2, "The June review listed the portal."),
            ],
            review: None,
        };
        let note = |excerpt: &str| AnswerGap {
            kind: AnswerIssue::UnsupportedClaim,
            excerpt: excerpt.into(),
            input_cue: Some("June review".into()),
        };
        attach_answer_review(&mut input, answer, note("The source proved it."));
        assert!(input.review.is_none());
        attach_answer_review(&mut input, answer, note(answer));
        assert_eq!(input.review.as_ref().unwrap().excerpt, answer);
        assert!(input.submitted[0].shared_excerpt.is_none());
        assert_eq!(
            input.submitted[1].shared_excerpt.as_deref(),
            Some("June review")
        );

        input.submitted[1].shared_excerpt = None;
        input.submitted[0].text = "The June review was postponed.".into();
        attach_answer_review(&mut input, answer, note(answer));
        assert!(
            input
                .submitted
                .iter()
                .all(|entry| entry.shared_excerpt.is_none())
        );
    }
}
