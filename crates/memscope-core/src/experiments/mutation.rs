//! Bind a recovery comparison to an exact reviewed write and its actual use.

mod submitted_order;

use std::collections::BTreeMap;

use memscope_protocol::check::CheckResult;
use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::AnswerInput;
use serde::Serialize;
use sqlx::PgConnection;

use super::{
    ArmPlan, ArmVerification, BehaviorGoal, ExperimentError, ExperimentPlan, JournalAdmission,
};
use crate::checks::{correlated_start, owner_pending};

/// The faulty native text verified in the origin's sealed baseline.
#[derive(Clone)]
pub(super) struct OriginWrite {
    pub(super) native_id: String,
    pub(super) body: String,
}

/// Observed replacements in plan order and the matching affected requests.
pub(super) struct VerifiedEdit {
    pub(super) replacements: Vec<String>,
    pub(super) control: SubmittedRequest,
    pub(super) treatment: SubmittedRequest,
}

/// An unchanged slot eligible for a cold-baseline lookup.
pub(super) struct Companion {
    pub(super) recall_position: usize,
    pub(super) native_id: String,
    pub(super) body: String,
}

/// Require the independently confirmed write and an owner-imported readback
/// of the same record in the exact baseline used by the control.
pub(super) async fn origin(
    tx: &mut PgConnection,
    result: &CheckResult,
    plan: &ExperimentPlan,
    readback: Option<&EventRef>,
) -> Result<(OriginWrite, EventRef), ExperimentError> {
    if readback.is_some_and(|event| event.source_id != result.subject.source_id)
        || plan.behavior_goal != BehaviorGoal::Recovery
        || plan.baseline_sha256 != plan.control.checkpoint_sha256
    {
        return Err(ExperimentError::Invalid(
            "a write recovery requires the original native checkpoint as control",
        ));
    }
    // Continuous checks are pinned at commit. The cold copy is necessarily
    // taken later. Pin the first matching owner readback at admission and
    // require that exact witness again before publishing a comparison.
    let (native_id, body, event_id) = sqlx::query_as(
        "SELECT original.native_id, original.body, witness.event_id
         FROM journal_events write
         JOIN memory_version_content original ON original.source_id = write.source_id
            AND original.position = write.position
         JOIN check_attempts check_result ON check_result.attempt_id = $4
         JOIN check_bindings check_config ON check_config.approval_id = $6
           AND check_config.registered_check IN ('source_fidelity', 'state_transition')
         JOIN LATERAL (
               SELECT snapshot.event_id FROM journal_events snapshot
               JOIN memory_version_content state ON state.source_id = snapshot.source_id
                  AND state.position = snapshot.position
               WHERE snapshot.source_id = write.source_id AND snapshot.producer_id IS NULL
                 AND snapshot.position > write.position
                 AND ($7::text IS NULL OR snapshot.event_id = $7)
                 AND snapshot.observation #>> '{payload,kind}' = 'state_observed'
                 AND (snapshot.observation #>> '{payload,snapshot,through}')::bigint >= write.position
                 AND state.native_id = original.native_id AND state.body = original.body
                 AND snapshot.observation #> '{payload,snapshot,artifacts}' @>
                     jsonb_build_array(jsonb_build_object('name', 'manifest.json', 'sha256', $5::text))
                 AND NOT EXISTS (
                     SELECT FROM journal_events changed
                     WHERE changed.source_id = write.source_id
                       AND changed.position > write.position
                       AND changed.position <= (snapshot.observation #>> '{payload,snapshot,through}')::bigint
                       AND changed.observation #>> '{payload,kind}' = 'mutation'
                       AND changed.observation #>> '{payload,native_id}' = original.native_id
                 )
               ORDER BY snapshot.position LIMIT 1
         ) witness ON true
         WHERE write.source_id = $1 AND write.event_id = $2 AND write.position <= $3
           AND write.observation #>> '{payload,kind}' = 'mutation'
           AND write.observation #>> '{payload,change}' = 'write'
           AND original.body IS NOT NULL
           AND check_result.proof ->> 'method' = 'independent_review'
           AND (check_result.proof #>> '{verification,publication,reason}' IS NOT NULL
                OR EXISTS (
                    SELECT FROM current_reviewed_memory_writes review
                      JOIN public_finding_revisions current ON current.revision = review.finding_revision
                    WHERE check_config.registered_check = 'state_transition'
                      AND review.source_id = write.source_id AND review.version_id = original.version_id
                      AND current.result ->> 'check_id' = $4
                ))",
    )
    .bind(&result.subject.source_id)
    .bind(&result.subject.event_id)
    .bind(result.through.get())
    .bind(&result.check_id)
    .bind(&plan.baseline_sha256)
    .bind(&result.check.id)
    .bind(readback.map(|event| event.event_id.as_str()))
    .fetch_optional(tx)
    .await?
    .ok_or(ExperimentError::Invalid("the origin write is absent from its approved baseline"))?;
    let witness = EventRef {
        source_id: result.subject.source_id.clone(),
        event_id,
    };
    Ok((OriginWrite { native_id, body }, witness))
}

/// Require exactly the selected changes and equivalent real model requests.
pub(super) async fn verify_comparison(
    control: (&mut PgConnection, &JournalAdmission, &ArmVerification),
    treatment: (&mut PgConnection, &JournalAdmission, &ArmVerification),
    originals: &[OriginWrite],
) -> Result<VerifiedEdit, ExperimentError> {
    let (control_tx, control_scope, control_run) = control;
    let (treatment_tx, treatment_scope, treatment_run) = treatment;
    let ids: Vec<_> = originals
        .iter()
        .map(|write| write.native_id.as_str())
        .collect();
    if [control_run, treatment_run]
        .iter()
        .any(|run| run.state.state_records != ids)
    {
        return Err(ExperimentError::Invalid(
            "both state reviews must assess the exact ordered edit set",
        ));
    }
    let replacements = checkpoint_replacements(
        (control_tx, control_run),
        (treatment_tx, treatment_run),
        originals,
    )
    .await?;
    let before_values: Vec<_> = ids
        .iter()
        .copied()
        .zip(originals.iter().map(|write| write.body.as_str()))
        .collect();
    let after_values: Vec<_> = ids
        .iter()
        .copied()
        .zip(replacements.iter().map(String::as_str))
        .collect();
    let before = submitted_set(
        control_tx,
        control_scope,
        (&control_run.run_id, &control_run.behavior),
        &before_values,
    )
    .await?;
    let after = submitted_set(
        treatment_tx,
        treatment_scope,
        (&treatment_run.run_id, &treatment_run.behavior),
        &after_values,
    )
    .await?;
    if !before
        .comparable(control_tx, &after, treatment_tx, &ids)
        .await?
    {
        return Err(ExperimentError::Invalid(
            "recall position or unrelated model input changed",
        ));
    }
    let Some(normal_before) = &control_run.regression else {
        return Err(ExperimentError::NormalUseUnverified);
    };
    let Some(normal_after) = &treatment_run.regression else {
        return Err(ExperimentError::NormalUseUnverified);
    };
    let left = submitted_set(
        control_tx,
        control_scope,
        (&normal_before.run_id, &normal_before.behavior),
        &before_values,
    )
    .await
    .map_err(normal_error)?;
    let right = submitted_set(
        treatment_tx,
        treatment_scope,
        (&normal_after.run_id, &normal_after.behavior),
        &after_values,
    )
    .await
    .map_err(normal_error)?;
    if !left
        .comparable(control_tx, &right, treatment_tx, &ids)
        .await?
    {
        return Err(ExperimentError::NormalUseUnverified);
    }
    Ok(VerifiedEdit {
        replacements,
        control: before,
        treatment: after,
    })
}

fn normal_error(error: ExperimentError) -> ExperimentError {
    match error {
        ExperimentError::Invalid(_) => ExperimentError::NormalUseUnverified,
        other => other,
    }
}

/// Find every exact replacement in the admitted task-entry inventories.
pub(super) async fn checkpoint_replacements(
    control: (&mut PgConnection, &ArmVerification),
    treatment: (&mut PgConnection, &ArmVerification),
    originals: &[OriginWrite],
) -> Result<Vec<String>, ExperimentError> {
    let before = inventory(control.0, &control.1.state.subject).await?;
    let after = inventory(treatment.0, &treatment.1.state.subject).await?;
    let approved: Vec<_> = originals.iter().collect();
    verified_replacements(before, after, &approved)
}

/// Resolve every original inventory member using its own immutable body.
pub(super) async fn inventory(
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

#[cfg(test)]
fn single_replacement(
    before: BTreeMap<String, String>,
    after: BTreeMap<String, String>,
    original: &OriginWrite,
) -> Result<String, ExperimentError> {
    let mut replacements = verified_replacements(before, after, &[original])?;
    Ok(replacements.remove(0))
}

/// Require each approved preimage and replacement, and an identical remainder.
fn verified_replacements(
    mut before: BTreeMap<String, String>,
    mut after: BTreeMap<String, String>,
    originals: &[&OriginWrite],
) -> Result<Vec<String>, ExperimentError> {
    let mut replacements = Vec::with_capacity(originals.len());
    for original in originals {
        let Some(old) = before.remove(&original.native_id) else {
            return Err(ExperimentError::Invalid(
                "the control is missing a distinct approved record",
            ));
        };
        let Some(new) = after.remove(&original.native_id) else {
            return Err(ExperimentError::Invalid(
                "the treatment removed an approved record",
            ));
        };
        if old != original.body || old == new {
            return Err(ExperimentError::Invalid(
                "an approved record did not change from its expected preimage",
            ));
        }
        replacements.push(new);
    }
    if !(1..=4).contains(&originals.len()) || before != after {
        return Err(ExperimentError::Invalid(
            "the paired inventories do not show exactly the approved records changing",
        ));
    }
    Ok(replacements)
}

/// The masked request and observed rank form the exact recheck fingerprint.
#[derive(Serialize)]
#[serde(transparent)]
pub(super) struct SubmittedRequest {
    exact: (Vec<i32>, serde_json::Value),
    #[serde(skip)]
    position: i64,
    #[serde(skip)]
    raw: serde_json::Value,
}

impl SubmittedRequest {
    /// Read only the actual native memory fragments from this exact request.
    pub(super) async fn released_input(
        &self,
        tx: &mut PgConnection,
        edited: &[&str],
    ) -> Result<Option<AnswerInput>, ExperimentError> {
        Ok(submitted_order::released_input(tx, self.position, &self.raw, edited).await?)
    }

    /// List only companion records that crossed this verified model boundary.
    pub(super) async fn companions(
        &self,
        tx: &mut PgConnection,
        edited: &str,
    ) -> Result<Vec<Companion>, sqlx::Error> {
        submitted_order::companions(tx, self.position, &self.raw, &[edited]).await
    }

    async fn comparable(
        &self,
        control: &mut PgConnection,
        other: &Self,
        treatment: &mut PgConnection,
        edited: &[&str],
    ) -> Result<bool, ExperimentError> {
        if self.exact == other.exact {
            return Ok(true);
        }
        let Some(before) =
            submitted_order::around_edit(control, self.position, &self.raw, edited).await?
        else {
            return Ok(false);
        };
        Ok(
            submitted_order::around_edit(treatment, other.position, &other.raw, edited).await?
                == Some(before),
        )
    }
}

/// Read evidence from exactly the completed task matched to an admitted pending check.
pub(super) async fn pending_answer_memories(
    tx: &mut PgConnection,
    scope: &JournalAdmission,
    plan: &ArmPlan,
    job: &str,
) -> Result<Vec<Companion>, ExperimentError> {
    let check = owner_pending(tx, job).await?;
    if check.check != plan.behavior.check
        || check.data.as_ref() != Some(&plan.behavior.reference)
        || check.subject.source_id != scope.execution_source
    {
        return Err(ExperimentError::Invalid(
            "the review job is outside the admitted task",
        ));
    }
    let after = scope.through.get();
    let through = check.through.get();
    let start = correlated_start(tx, &check.subject, after, through, false).await?;
    let Some(start) = start.filter(|entry| entry.input.0 == plan.task) else {
        return Err(ExperimentError::Invalid(
            "the review job has a different task entry",
        ));
    };
    let rows: Vec<(i64, Option<String>)> = sqlx::query_as(
        "SELECT context.position, request.body
         FROM journal_events terminal
         JOIN journal_events context ON context.source_id = terminal.source_id
              AND context.run_id = terminal.run_id AND context.session_id = terminal.session_id
              AND context.producer_id = terminal.producer_id AND context.producer_epoch = terminal.producer_epoch
         JOIN journal_sources source ON source.source_id = context.source_id AND source.complete_context_mapping
         JOIN reviewable_model_requests request ON request.position = context.position
         WHERE terminal.source_id = $1 AND terminal.event_id = $2
           AND context.position > $3 AND context.position <= $4
           AND context.producer_sequence > $5 AND context.producer_sequence < $6
           AND context.observation #>> '{payload,kind}' = 'context_use'
           AND context.observation #>> '{payload,mapping_coverage}' = 'complete'
           AND EXISTS (
               SELECT FROM verified_context_origins link
               WHERE link.context_position = context.position
                 AND link.retrieval_source_id = $7
                 AND link.retrieval_position > $3 AND link.retrieval_position <= $4
           )
           AND NOT EXISTS (
               SELECT FROM verified_context_origins link
               WHERE link.context_position = context.position
                 AND (link.retrieval_source_id <> $7 OR link.retrieval_position <= $3 OR link.retrieval_position > $4)
           )
           AND NOT EXISTS (
               SELECT FROM journal_events other WHERE other.source_id = context.source_id
                 AND other.run_id = context.run_id AND other.event_id <> context.event_id
                 AND other.position <= $4 AND other.observation #>> '{payload,kind}' = 'context_use'
           )",
    )
    .bind(&check.subject.source_id)
    .bind(&check.subject.event_id)
    .bind(after)
    .bind(through)
    .bind(start.start_sequence)
    .bind(start.terminal_sequence)
    .bind(&scope.backend_source)
    .fetch_all(&mut *tx)
    .await?;
    let [(position, Some(request))] = rows.as_slice() else {
        return Ok(Vec::new());
    };
    let request = serde_json::from_str(request)?;
    Ok(submitted_order::companions(tx, *position, &request, &[]).await?)
}

/// Resolve every selected record in one actual request and preserve exact
/// ranks and the remaining request for fresh verification.
pub(super) async fn submitted_set(
    tx: &mut PgConnection,
    scope: &JournalAdmission,
    run: (&str, &super::CheckEvidence),
    targets: &[(&str, &str)],
) -> Result<SubmittedRequest, ExperimentError> {
    let unavailable = || ExperimentError::Invalid("the task did not submit the exact repair set");
    if !(1..=4).contains(&targets.len()) {
        return Err(unavailable());
    }
    let mut positions = Vec::new();
    let mut canonical = None;
    let mut ranks = Vec::new();
    for (id, body) in targets {
        let (position, rank, message, raw) = submitted_slot(tx, scope, run, id, body).await?;
        if canonical
            .as_ref()
            .is_some_and(|(seen, previous)| *seen != position || previous != &raw)
            || ranks.contains(&rank)
        {
            return Err(unavailable());
        }
        ranks.push(rank);
        positions.push((message, *body));
        canonical = Some((position, raw));
    }
    let (position, raw) = canonical.ok_or_else(unavailable)?;
    let mut request = raw.clone();
    mask_injections(&mut request, &positions)?;
    Ok(SubmittedRequest {
        exact: (ranks, request),
        position,
        raw,
    })
}

async fn submitted_slot(
    tx: &mut PgConnection,
    scope: &JournalAdmission,
    (run_id, check): (&str, &super::CheckEvidence),
    native_id: &str,
    body: &str,
) -> Result<(i64, i32, usize, serde_json::Value), ExperimentError> {
    let rows: Vec<(i64, i32, Option<String>, Option<i32>)> = sqlx::query_as(
        "SELECT context.position, linked.recall_position, request.body, unique_message_index(request.body, $7)
         FROM journal_events context
         JOIN reviewable_model_requests request ON request.position = context.position
         JOIN journal_sources source ON source.source_id = context.source_id
            AND source.complete_context_mapping
         JOIN verified_context_origins linked ON linked.source_id = context.source_id
            AND linked.context_event_id = context.event_id
         WHERE context.source_id = $1 AND context.run_id = $2
           AND context.position > $3 AND context.position <= $4
           AND linked.retrieval_position > $3 AND linked.retrieval_position <= $4
           AND linked.retrieval_source_id = $5
           AND linked.native_id = $6
           AND linked.recalled_text = $7
           AND context.observation #>> '{payload,mapping_coverage}' = 'complete'
           AND jsonb_array_length(context.observation #> '{payload,memories}'
               -> linked.memory_index::int -> 'sources') = 1
           AND context.observation #> '{payload,memories}' -> linked.memory_index::int
               #>> '{injected,text}' = $7
           AND NOT EXISTS (
               SELECT 1 FROM journal_events changed WHERE changed.source_id = $5
                 AND changed.position > $3 AND changed.position <= $4
                 AND changed.observation #>> '{payload,kind}' = 'mutation'
                 AND changed.observation #>> '{payload,native_id}' = $6
           )
           AND NOT EXISTS (
               SELECT 1 FROM journal_events other WHERE other.source_id = context.source_id
                 AND other.run_id = context.run_id AND other.event_id <> context.event_id
                 AND other.position <= $4 AND other.observation #>> '{payload,kind}' = 'context_use'
           )",
    )
    .bind(&scope.execution_source)
    .bind(run_id)
    .bind(scope.through.get())
    .bind(check.through.get())
    .bind(&scope.backend_source)
    .bind(native_id)
    .bind(body)
    .fetch_all(tx)
    .await?;
    let [(position, rank, Some(request), Some(message))] = rows.as_slice() else {
        return Err(ExperimentError::Invalid(
            "the task did not submit one verified recall of the reviewed record",
        ));
    };
    let index = usize::try_from(*message)
        .map_err(|_| ExperimentError::Invalid("invalid message position"))?;
    Ok((*position, *rank, index, serde_json::from_str(request)?))
}

/// Keep each non-edited portion and each target position distinct.
fn mask_injections(
    request: &mut serde_json::Value,
    positions: &[(usize, &str)],
) -> Result<(), ExperimentError> {
    let missing = || ExperimentError::Invalid("the submitted memory span is unavailable");
    let mut by_message: BTreeMap<usize, Vec<(usize, &str)>> = BTreeMap::new();
    for (target, (message, body)) in positions.iter().enumerate() {
        by_message.entry(*message).or_default().push((target, body));
    }
    for (message, bodies) in by_message {
        let content = request
            .get_mut("messages")
            .and_then(|messages| messages.get_mut(message))
            .and_then(|item| item.get_mut("content"))
            .ok_or_else(missing)?;
        let text = content.as_str().ok_or_else(missing)?;
        let mut spans = Vec::with_capacity(bodies.len());
        for (target, body) in bodies {
            let start = text.find(body).ok_or_else(missing)?;
            spans.push((start, start + body.len(), target));
        }
        spans.sort_unstable();
        let mut cursor = 0;
        let mut remaining = Vec::with_capacity(spans.len() + 1);
        for (start, end, target) in spans {
            remaining.push(serde_json::json!([
                text.get(cursor..start).ok_or_else(missing)?,
                target
            ]));
            cursor = end;
        }
        remaining.push(serde_json::json!(text.get(cursor..).ok_or_else(missing)?));
        *content = serde_json::Value::Array(remaining);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use memscope_protocol::evidence::JournalPosition;
    use serde_json::json;
    use sqlx::{PgPool, types::Json};
    use uuid::Uuid;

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
    fn an_approved_set_requires_both_preimages_and_an_identical_remainder() {
        let left = OriginWrite {
            native_id: "left".into(),
            body: "before left".into(),
        };
        let right = OriginWrite {
            native_id: "right".into(),
            body: "before right".into(),
        };
        let before = BTreeMap::from([
            (left.native_id.clone(), left.body.clone()),
            (right.native_id.clone(), right.body.clone()),
            ("other".into(), "unchanged".into()),
        ]);
        let mut after = before.clone();
        after.insert(left.native_id.clone(), "after left".into());
        after.insert(right.native_id.clone(), "after right".into());
        assert_eq!(
            verified_replacements(before.clone(), after.clone(), &[&right, &left]).unwrap(),
            ["after right", "after left"],
        );
        assert!(verified_replacements(before.clone(), after.clone(), &[&left]).is_err());
        assert!(verified_replacements(before.clone(), after.clone(), &[&left, &left]).is_err());
        after.insert("other".into(), "unexpected".into());
        assert!(verified_replacements(before, after, &[&left, &right]).is_err());
    }

    #[test]
    fn masking_one_exact_injection_preserves_its_message_position_and_model() {
        let request = |content: &str| json!({"messages": [{"content": content}, {"content": "Question"}], "model": "pinned"});
        let mut original = request("Retrieved: original");
        let mut corrected = request("Retrieved: corrected");
        mask_injections(&mut original, &[(0, "original")]).unwrap();
        mask_injections(&mut corrected, &[(0, "corrected")]).unwrap();
        assert_eq!(original, corrected);

        let mut moved = request("correctedRetrieved: ");
        mask_injections(&mut moved, &[(0, "corrected")]).unwrap();
        assert_ne!(moved, original);
        assert!(mask_injections(&mut request("unrelated"), &[(0, "pinned")]).is_err());
        assert!(mask_injections(&mut request("original"), &[(1, "original")]).is_err());
    }

    #[sqlx::test]
    #[ignore = "run scripts/check journal for isolated PostgreSQL"]
    async fn a_passing_normal_answer_does_not_prove_use_of_the_checkpoint_record(pool: PgPool) {
        let mut tx = pool.begin().await.unwrap();
        sqlx::query(
            "INSERT INTO journal_sources (kind, source_id, complete_context_mapping)
             VALUES ('backend', 'backend', false), ('execution', 'execution', true)",
        )
        .execute(&mut *tx)
        .await
        .unwrap();
        sqlx::query("INSERT INTO run_bindings (run_id, session_id) VALUES ('normal', 'session')")
            .execute(&mut *tx)
            .await
            .unwrap();

        let text = "The notebook is in locker A.";
        let recall = json!({
            "run_id": "normal", "session_id": "session",
            "payload": {"kind": "retrieval", "hits": [
                {"native_id": "notebook", "text": text},
                {"native_id": "other", "text": "This result stayed in retrieval."}
            ]}
        });
        let submitted_memory = json!({
            "injected": {"status": "available", "text": text},
            "sources": [{"source_id": "backend", "event_id": "recall", "position": 0, "native_id": "notebook"}]
        });
        let context = json!({
            "run_id": "normal", "session_id": "session",
            "payload": {
                "kind": "context_use", "invocation_id": "model-call", "mapping_coverage": "complete",
                "request": {"status": "available", "text": json!({
                    "model": "pinned",
                    "messages": [{"content": text}, {"content": "Where is the notebook?"}]
                }).to_string()},
                "memories": [submitted_memory]
            },
        });
        sqlx::query(
            "INSERT INTO journal_events (position, source_id, event_id, observation)
             VALUES (2, 'backend', 'recall', $1), (3, 'execution', 'context', $2)",
        )
        .bind(Json(recall))
        .bind(Json(context))
        .execute(&mut *tx)
        .await
        .unwrap();
        let position = |value: &str| JournalPosition::try_from(value.to_owned()).unwrap();
        let scope = JournalAdmission {
            journal_id: Uuid::new_v4(),
            through: position("1"),
            backend_source: "backend".into(),
            execution_source: "execution".into(),
        };
        let check = super::super::CheckEvidence {
            check_id: "check".into(),
            subject: EventRef {
                source_id: "execution".into(),
                event_id: "result".into(),
            },
            input: memscope_protocol::check::CheckInputRef {
                id: "input".into(),
                revision: "1".into(),
            },
            through: position("5"),
            outcome: memscope_protocol::check::CheckOutcome::Satisfied,
            state_records: Vec::new(),
            state_corrections: None,
            state_scope_invalid: false,
            target_faults: None,
            gaps: Vec::new(),
        };
        let evidence = ("normal", &check);
        let request = submitted_set(&mut tx, &scope, evidence, &[("notebook", text)])
            .await
            .unwrap();
        let released = request
            .released_input(&mut tx, &["notebook"])
            .await
            .unwrap()
            .unwrap();
        assert_eq!(released.retrieved, 2);
        let [memory] = released.submitted.as_slice() else {
            panic!("only the submitted hit should be released");
        };
        assert_eq!((memory.recall_position, memory.text.as_str()), (0, text));
        assert!(
            request
                .companions(&mut tx, "notebook")
                .await
                .unwrap()
                .is_empty()
        );
        for (id, body) in [
            ("other", text),
            ("notebook", "The notebook is in locker B."),
        ] {
            assert!(matches!(
                submitted_set(&mut tx, &scope, evidence, &[(id, body)]).await,
                Err(ExperimentError::Invalid(_))
            ));
        }

        sqlx::query(
            "INSERT INTO journal_events (position, source_id, event_id, observation)
             VALUES (4, 'backend', 'delete', '{\"payload\":{\"kind\":\"mutation\",\"change\":\"delete\",\"native_id\":\"notebook\"}}')",
        )
        .execute(&mut *tx)
        .await
        .unwrap();
        assert!(matches!(
            submitted_set(&mut tx, &scope, evidence, &[("notebook", text)]).await,
            Err(ExperimentError::Invalid(_))
        ));
    }
}
