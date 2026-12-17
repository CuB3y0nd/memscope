//! Select only the observations explicitly approved for a public repair review.

use memscope_protocol::{ComparedAnswers, RecoveryEvidence};
use serde_json::Value;
use sqlx::PgConnection;

use super::{ArmVerification, CheckEvidence, ExperimentError, JournalAdmission, evidence};
use crate::checks::correlated_start;

/// Keep each exact published value bounded without altering the captured data.
const MAX_PUBLISHED_TEXT_BYTES: usize = 8192;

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
        affected,
        normal,
    })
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
    let answer = terminal_text(arm.connection, arm.scope, check).await?;
    Ok((task, answer))
}

/// Read only text from the owner field of the exact evaluated terminal event.
/// Resolve a verified bounded content object when the body arrived separately.
async fn terminal_text(
    tx: &mut PgConnection,
    scope: &JournalAdmission,
    check: &CheckEvidence,
) -> Result<String, ExperimentError> {
    let (_, event) = evidence::observation(tx, &check.subject, check, scope).await?;
    let output = &event["payload"]["output"];
    if !output.is_null() {
        return Ok(publishable_text(output.as_str())?.to_owned());
    }
    let body: Option<String> = sqlx::query_scalar(
        "SELECT convert_from(string_agg(chunk.bytes, ''::bytea ORDER BY chunk.chunk_index), 'UTF8')
         FROM content_refs reference
         JOIN content_objects object USING (content_id)
         JOIN content_chunks chunk USING (content_id)
         WHERE reference.source_id = $1 AND reference.event_id = $2
           AND reference.field = 'task_output' AND object.verified AND object.source_complete
           AND object.byte_length <= $3",
    )
    .bind(&check.subject.source_id)
    .bind(&check.subject.event_id)
    .bind(MAX_PUBLISHED_TEXT_BYTES as i64)
    .fetch_one(tx)
    .await?;
    let decoded: Option<String> = body.as_deref().map(serde_json::from_str).transpose()?;
    Ok(publishable_text(decoded.as_deref())?.to_owned())
}

fn publishable_text(text: Option<&str>) -> Result<&str, ExperimentError> {
    text.filter(|text| !text.trim().is_empty() && text.len() <= MAX_PUBLISHED_TEXT_BYTES)
        .ok_or(ExperimentError::Invalid(
            "the selected published text is unavailable or exceeds the publication limit",
        ))
}
