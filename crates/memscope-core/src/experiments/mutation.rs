//! Bind a recovery comparison to an exact reviewed write and its actual use.

use std::collections::BTreeMap;

use memscope_protocol::{CheckResult, EventRef};
use sqlx::PgConnection;

use super::{ArmVerification, BehaviorGoal, ExperimentError, ExperimentPlan, JournalAdmission};

/// The faulty native text verified in the origin's sealed baseline.
pub(super) struct OriginWrite {
    pub(super) native_id: String,
    pub(super) body: String,
}

/// Require the independently confirmed write and an owner-imported readback
/// of the same record in the exact baseline used by the control.
pub(super) async fn origin(
    tx: &mut PgConnection,
    result: &CheckResult,
    plan: &ExperimentPlan,
) -> Result<OriginWrite, ExperimentError> {
    if plan.behavior_goal != BehaviorGoal::Recovery
        || plan.baseline_sha256 != plan.control.checkpoint_sha256
    {
        return Err(ExperimentError::Invalid(
            "a write recovery requires the original native checkpoint as control",
        ));
    }
    let (native_id, body) = sqlx::query_as(
        "SELECT original.native_id, original.body
         FROM journal_events write
         JOIN memory_version_content original ON original.source_id = write.source_id
            AND original.position = write.position
         JOIN check_attempts check_result ON check_result.attempt_id = $4
         WHERE write.source_id = $1 AND write.event_id = $2 AND write.position <= $3
           AND write.observation #>> '{payload,kind}' = 'mutation'
           AND write.observation #>> '{payload,change}' = 'write'
           AND original.body IS NOT NULL
           AND check_result.proof ->> 'method' = 'independent_review'
           AND check_result.proof #>> '{verification,publication,reason}' IS NOT NULL
           AND EXISTS (
               SELECT 1 FROM journal_events snapshot
               JOIN memory_version_content state ON state.source_id = snapshot.source_id
                  AND state.position = snapshot.position
               WHERE snapshot.source_id = write.source_id AND snapshot.producer_id IS NULL
                 AND snapshot.position > write.position AND snapshot.position <= $3
                 AND snapshot.observation #>> '{payload,kind}' = 'state_observed'
                 AND (snapshot.observation #>> '{payload,snapshot,through}')::bigint >= write.position
                 AND state.native_id = original.native_id AND state.body = original.body
                 AND snapshot.observation #> '{payload,snapshot,artifacts}' @>
                     jsonb_build_array(jsonb_build_object('name', 'manifest.json', 'sha256', $5::text))
           )",
    )
    .bind(&result.subject.source_id)
    .bind(&result.subject.event_id)
    .bind(result.through.get())
    .bind(&result.check_id)
    .bind(&plan.baseline_sha256)
    .fetch_optional(tx)
    .await?
    .ok_or(ExperimentError::Invalid("the origin write is absent from its approved baseline"))?;
    Ok(OriginWrite { native_id, body })
}

/// Require complete verified inventories with one changed body and the same
/// actual model request after that known changed span is removed. Return the
/// exact replacement text for an explicitly approved evidence projection.
pub(super) async fn verify_comparison(
    control: (&mut PgConnection, &JournalAdmission, &ArmVerification),
    treatment: (&mut PgConnection, &JournalAdmission, &ArmVerification),
    original: &OriginWrite,
) -> Result<String, ExperimentError> {
    let (control_tx, control_scope, control_run) = control;
    let (treatment_tx, treatment_scope, treatment_run) = treatment;
    let control_state = inventory(control_tx, &control_run.state.subject).await?;
    let treatment_state = inventory(treatment_tx, &treatment_run.state.subject).await?;
    let replacement = single_replacement(control_state, treatment_state, original)?;
    let before = submitted(
        control_tx,
        control_scope,
        control_run,
        &original.native_id,
        &original.body,
    )
    .await?;
    let after = submitted(
        treatment_tx,
        treatment_scope,
        treatment_run,
        &original.native_id,
        &replacement,
    )
    .await?;
    if before != after {
        return Err(ExperimentError::Invalid(
            "recall position or unrelated model input changed",
        ));
    }
    Ok(replacement)
}

/// Resolve every original inventory member using its own immutable body.
async fn inventory(
    tx: &mut PgConnection,
    anchor: &EventRef,
) -> Result<BTreeMap<String, String>, ExperimentError> {
    let rows: Vec<(Option<String>, Option<String>)> = sqlx::query_as(
        "SELECT state.native_id, state.body
         FROM journal_events anchor
         CROSS JOIN LATERAL jsonb_array_elements_text(anchor.observation #> '{payload,members}') member(id)
         LEFT JOIN journal_events record ON record.source_id = anchor.source_id
           AND record.event_id = member.id AND record.position < anchor.position
           AND record.observation #>> '{payload,kind}' = 'state_observed'
           AND record.observation #> '{payload,snapshot}' = anchor.observation #> '{payload,snapshot}'
         LEFT JOIN memory_version_content state ON state.source_id = record.source_id
           AND state.position = record.position
         WHERE anchor.source_id = $1 AND anchor.event_id = $2",
    )
    .bind(&anchor.source_id)
    .bind(&anchor.event_id)
    .fetch_all(tx)
    .await?;
    let mut records = BTreeMap::new();
    for (id, body) in rows {
        let (Some(id), Some(body)) = (id, body) else {
            return Err(ExperimentError::Invalid(
                "an inventory member is unavailable",
            ));
        };
        if records.insert(id, body).is_some() {
            return Err(ExperimentError::Invalid(
                "an inventory repeats a native identity",
            ));
        }
    }
    Ok(records)
}

fn single_replacement(
    mut before: BTreeMap<String, String>,
    mut after: BTreeMap<String, String>,
    original: &OriginWrite,
) -> Result<String, ExperimentError> {
    let old = before.remove(&original.native_id);
    let new = after.remove(&original.native_id);
    if old.as_ref() != Some(&original.body) || new == old || before != after {
        return Err(ExperimentError::Invalid(
            "the paired inventories do not show only the reviewed record changing",
        ));
    }
    new.ok_or(ExperimentError::Invalid(
        "the treatment removed the reviewed record",
    ))
}

/// Recover the actual submitted request and its verified native recall rank.
/// Compare the request with one exact instance of the mapped text removed.
async fn submitted(
    tx: &mut PgConnection,
    scope: &JournalAdmission,
    run: &ArmVerification,
    native_id: &str,
    body: &str,
) -> Result<(i32, serde_json::Value), ExperimentError> {
    let rows: Vec<(i32, Option<String>)> = sqlx::query_as(
        "SELECT linked.recall_position,
            CASE context.observation #>> '{payload,request,status}'
              WHEN 'available' THEN context.observation #>> '{payload,request,text}'
              WHEN 'not_captured' THEN (
                SELECT convert_from(string_agg(chunk.bytes, ''::bytea ORDER BY chunk.chunk_index), 'UTF8')
                FROM content_refs reference
                JOIN content_objects object USING (content_id)
                JOIN content_chunks chunk USING (content_id)
                WHERE reference.source_id = context.source_id AND reference.event_id = context.event_id
                  AND reference.field = 'model_request' AND object.verified AND object.source_complete
                  AND object.byte_length <= 262144
              )
            END AS submitted
         FROM journal_events context
         JOIN journal_sources source ON source.source_id = context.source_id
            AND source.complete_context_mapping
         JOIN verified_context_recalls linked ON linked.source_id = context.source_id
            AND linked.context_event_id = context.event_id
         WHERE context.source_id = $1 AND context.run_id = $2
           AND context.position > $3 AND context.position <= $4
           AND linked.retrieval_position > $3 AND linked.retrieval_position <= $4
           AND linked.retrieval_source_id = $5
           AND linked.recall_hits -> linked.recall_position::int ->> 'native_id' = $6
           AND linked.recall_hits -> linked.recall_position::int ->> 'text' = $7
           AND context.observation #>> '{payload,mapping_coverage}' = 'complete'
           AND context.observation #> '{payload,memories}' -> linked.memory_index::int
               #>> '{injected,text}' = $7
           AND NOT EXISTS (
               SELECT 1 FROM journal_events other WHERE other.source_id = context.source_id
                 AND other.run_id = context.run_id AND other.event_id <> context.event_id
                 AND other.position <= $4 AND other.observation #>> '{payload,kind}' = 'context_use'
           )",
    )
    .bind(&scope.execution_source)
    .bind(&run.run_id)
    .bind(scope.through.get())
    .bind(run.behavior.through.get())
    .bind(&scope.backend_source)
    .bind(native_id)
    .bind(body)
    .fetch_all(tx)
    .await?;
    let [(rank, Some(request))] = rows.as_slice() else {
        return Err(ExperimentError::Invalid(
            "the task did not submit one verified recall of the reviewed record",
        ));
    };
    let mut request: serde_json::Value = serde_json::from_str(request)?;
    if mask(&mut request, body) != 1 {
        return Err(ExperimentError::Invalid(
            "the exact injected text is missing or ambiguous in the actual request",
        ));
    }
    Ok((*rank, request))
}

/// Walk values only. A memory cannot be a request field or match other keys.
fn mask(value: &mut serde_json::Value, body: &str) -> usize {
    match value {
        serde_json::Value::Object(items) => items.values_mut().map(|item| mask(item, body)).sum(),
        serde_json::Value::Array(items) => items.iter_mut().map(|item| mask(item, body)).sum(),
        serde_json::Value::String(text) => {
            let matches = text.matches(body).count();
            if matches == 1 {
                *text = text.replacen(body, "", 1);
            }
            matches
        }
        _ => 0,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn only_the_reviewed_body_may_change() {
        let origin = OriginWrite {
            native_id: "affected".into(),
            body: "original".into(),
        };
        let before = BTreeMap::from([
            ("affected".to_owned(), "original".to_owned()),
            ("unrelated".to_owned(), "keep".to_owned()),
        ]);
        let mut after = before.clone();
        after.insert("affected".into(), "corrected".into());
        assert_eq!(
            single_replacement(before.clone(), after.clone(), &origin).unwrap(),
            "corrected",
        );
        after.insert("unrelated".into(), "lost".into());
        assert!(single_replacement(before.clone(), after.clone(), &origin).is_err());
        after.remove("affected");
        assert!(single_replacement(before, after, &origin).is_err());
    }

    #[test]
    fn masking_one_exact_injection_preserves_other_request_content() {
        let mut original =
            json!({"messages": ["Retrieved: original", "Question"], "model": "pinned"});
        let mut corrected =
            json!({"messages": ["Retrieved: corrected", "Question"], "model": "pinned"});
        assert_eq!(mask(&mut original, "original"), 1);
        assert_eq!(mask(&mut corrected, "corrected"), 1);
        assert_eq!(original, corrected);

        let mut repeated = json!({"messages": ["original", "Question about original"]});
        assert_eq!(mask(&mut repeated, "original"), 2);
        let mut altered =
            json!({"messages": ["Retrieved: corrected", "Other question"], "model": "pinned"});
        assert_eq!(mask(&mut altered, "corrected"), 1);
        assert_ne!(altered, original);
    }
}
