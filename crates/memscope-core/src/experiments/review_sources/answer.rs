//! Supply independently captured sources for additional claims in paired answers.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::observation::{Observation, ObservationEvent};
use serde::Serialize;
use sqlx::{PgConnection, postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use super::{RELATED_BYTES, append_business_time, baseline_writes, original_for_write};
use crate::checks::trusted_transition;
use crate::evidence::business_time::matches_task_input;
use crate::experiments::{
    ExperimentAdministration, ExperimentError, ExperimentScope, admission, current_finding,
    journal_scope, mutation, same_scope,
};
use crate::findings::parse_revision;

/// A source in the frozen origin, retained privately for the answer reviewer.
#[derive(Serialize)]
pub struct AnswerSource {
    write: EventRef,
    source: EventRef,
    text: String,
}

impl ExperimentAdministration {
    /// Resolve original evidence for unchanged records verified in both affected requests.
    ///
    /// The independent task requirements were frozen at admission. These sources
    /// can corroborate claims actually made in an answer. They stay within the
    /// owner-side review and cannot supply new obligations or edit authority.
    ///
    /// # Errors
    /// Denies unmatched experiment arms, revoked Findings, and unrelated jobs.
    pub async fn answer_sources(
        &self,
        origin: &str,
        id: Uuid,
        control_job: &str,
        treatment_job: &str,
    ) -> Result<Vec<AnswerSource>, ExperimentError> {
        let mut control = self.control.begin().await?;
        let mut treatment = self.treatment.begin().await?;
        let admitted = admission(&mut control, id).await?;
        let ExperimentScope::Finding {
            journal_id,
            finding_id,
            revision,
            check_id,
            baseline_readback: Some(readback),
        } = &admitted.scope
        else {
            return Err(ExperimentError::NotFound);
        };
        if !same_scope(&admitted.control, &journal_scope(&mut control).await?)
            || !same_scope(&admitted.treatment, &journal_scope(&mut treatment).await?)
        {
            return Err(ExperimentError::NotFound);
        }

        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(origin)
            .await?;
        let mut origin = pool.begin().await?;
        let version = parse_revision(revision)?;
        let (owner, result, _, _) = current_finding(&mut origin, finding_id, version).await?;
        if owner != *journal_id || result.check_id != *check_id {
            return Err(ExperimentError::NotFound);
        }

        let left = mutation::pending_answer_memories(
            &mut control,
            &admitted.control,
            &admitted.plan.control,
            control_job,
        )
        .await?;
        let right = mutation::pending_answer_memories(
            &mut treatment,
            &admitted.treatment,
            &admitted.plan.treatment,
            treatment_job,
        )
        .await?;
        let (identities, bodies): (Vec<_>, Vec<_>) = left
            .iter()
            .filter(|before| {
                right
                    .iter()
                    .any(|after| before.native_id == after.native_id && before.body == after.body)
            })
            .map(|slot| (slot.native_id.as_str(), slot.body.as_str()))
            .unzip();
        if identities.is_empty() {
            return Ok(Vec::new());
        }
        let candidates = baseline_writes(&mut origin, readback, &identities, &bodies).await?;
        let mut budget = 2 * RELATED_BYTES;
        let mut sources: Vec<AnswerSource> = Vec::new();
        for (_, event_id, through) in candidates {
            let write = EventRef {
                source_id: readback.source_id.clone(),
                event_id,
            };
            let (source, text) = if let Some(change) =
                trusted_transition(&mut origin, &write, through, None).await?
            {
                let notice = change.notice_ref();
                let text =
                    notice_with_time(&mut origin, &notice, through, change.basis().1).await?;
                (notice, text)
            } else if let Some(input) = original_for_write(&mut origin, &write, through).await? {
                let text = input.review_text();
                (input.extraction, text)
            } else {
                continue;
            };
            if text.len() <= budget && !sources.iter().any(|other| other.text == text) {
                budget -= text.len();
                sources.push(AnswerSource {
                    write,
                    source,
                    text,
                });
            }
        }
        Ok(sources)
    }
}

async fn notice_with_time(
    tx: &mut PgConnection,
    notice: &EventRef,
    through: i64,
    body: &str,
) -> Result<String, sqlx::Error> {
    let recorded: Option<Json<Observation>> = sqlx::query_scalar(
        "SELECT observation FROM journal_events WHERE source_id = $1 AND event_id = $2
           AND position <= $3 AND observation #>> '{payload,kind}' = 'task_started'",
    )
    .bind(&notice.source_id)
    .bind(&notice.event_id)
    .bind(through)
    .fetch_optional(tx)
    .await?;
    let mut text = body.to_owned();
    if let Some(Json(task)) = recorded
        && let ObservationEvent::TaskStarted { input } = task.payload
        && let Some(context) = task.request_context
        && matches_task_input(
            &context.business_time,
            &notice.source_id,
            &task.event_id,
            &input,
        )
    {
        append_business_time(&mut text, &context.business_time);
    }
    Ok(text)
}
