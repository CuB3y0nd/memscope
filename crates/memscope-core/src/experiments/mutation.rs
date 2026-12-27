//! Bind a recovery comparison to an exact reviewed write and its actual use.

use std::collections::BTreeMap;

use memscope_protocol::check::CheckResult;
use memscope_protocol::evidence::EventRef;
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
    let replacement = checkpoint_replacement(
        (control_tx, control_run),
        (treatment_tx, treatment_run),
        original,
    )
    .await?;
    let before = submitted(
        control_tx,
        control_scope,
        (&control_run.run_id, &control_run.behavior),
        &original.native_id,
        &original.body,
    )
    .await?;
    let after = submitted(
        treatment_tx,
        treatment_scope,
        (&treatment_run.run_id, &treatment_run.behavior),
        &original.native_id,
        &replacement,
    )
    .await?;
    if before != after {
        return Err(ExperimentError::Invalid(
            "recall position or unrelated model input changed",
        ));
    }
    if !preserves_protected_task(
        (control_tx, control_scope, control_run),
        (treatment_tx, treatment_scope, treatment_run),
        original,
        &replacement,
    )
    .await?
    {
        return Err(ExperimentError::NormalUseUnverified);
    }
    Ok(replacement)
}

/// Find the exact replacement in the admitted task-entry inventories.
pub(super) async fn checkpoint_replacement(
    control: (&mut PgConnection, &ArmVerification),
    treatment: (&mut PgConnection, &ArmVerification),
    original: &OriginWrite,
) -> Result<String, ExperimentError> {
    let before = inventory(control.0, &control.1.state.subject).await?;
    let after = inventory(treatment.0, &treatment.1.state.subject).await?;
    single_replacement(before, after, original)
}

/// A normal task supports a preservation claim only when both real requests
/// contain the correct checkpoint text, with comparable recall rank and input.
pub(super) async fn preserves_protected_task(
    control: (&mut PgConnection, &JournalAdmission, &ArmVerification),
    treatment: (&mut PgConnection, &JournalAdmission, &ArmVerification),
    original: &OriginWrite,
    replacement: &str,
) -> Result<bool, ExperimentError> {
    let (tx, scope, run) = control;
    let before = match protected_request(tx, scope, run, &original.native_id, &original.body).await
    {
        Ok(request) => request,
        Err(ExperimentError::Invalid(_)) => return Ok(false),
        Err(error) => return Err(error),
    };
    let (tx, scope, run) = treatment;
    match protected_request(tx, scope, run, &original.native_id, replacement).await {
        Ok(after) => Ok(before == after),
        Err(ExperimentError::Invalid(_)) => Ok(false),
        Err(error) => Err(error),
    }
}

/// Read the normal task's actual input using the same evidence rules as recovery.
pub(super) async fn protected_request(
    tx: &mut PgConnection,
    scope: &JournalAdmission,
    run: &ArmVerification,
    native_id: &str,
    body: &str,
) -> Result<(i32, serde_json::Value), ExperimentError> {
    let normal = run
        .regression
        .as_ref()
        .ok_or(ExperimentError::Invalid("missing the normal task"))?;
    submitted(
        tx,
        scope,
        (&normal.run_id, &normal.behavior),
        native_id,
        body,
    )
    .await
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
pub(super) async fn submitted(
    tx: &mut PgConnection,
    scope: &JournalAdmission,
    (run_id, check): (&str, &super::CheckEvidence),
    native_id: &str,
    body: &str,
) -> Result<(i32, serde_json::Value), ExperimentError> {
    let rows: Vec<(i32, Option<String>, Option<i32>)> = sqlx::query_as(
        "SELECT linked.recall_position, request.body, unique_message_index(request.body, $7)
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
    let [(rank, Some(request), Some(message))] = rows.as_slice() else {
        return Err(ExperimentError::Invalid(
            "the task did not submit one verified recall of the reviewed record",
        ));
    };
    let mut request: serde_json::Value = serde_json::from_str(request)?;
    let index = usize::try_from(*message)
        .map_err(|_| ExperimentError::Invalid("invalid message position"))?;
    mask_injection(&mut request, index, body)?;
    Ok((*rank, request))
}

/// Keep both sides of the verified span distinct. Deleting just the text
/// could make two different injection positions look like the same request.
fn mask_injection(
    request: &mut serde_json::Value,
    message: usize,
    body: &str,
) -> Result<(), ExperimentError> {
    let missing = || ExperimentError::Invalid("the submitted memory span is unavailable");
    let content = request
        .get_mut("messages")
        .and_then(|messages| messages.get_mut(message))
        .and_then(|item| item.get_mut("content"))
        .ok_or_else(missing)?;
    let (before, after) = content
        .as_str()
        .and_then(|text| text.split_once(body))
        .ok_or_else(missing)?;
    *content = serde_json::json!([before, after]);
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
    fn masking_one_exact_injection_preserves_its_message_position_and_model() {
        let request = |content: &str| json!({"messages": [{"content": content}, {"content": "Question"}], "model": "pinned"});
        let mut original = request("Retrieved: original");
        let mut corrected = request("Retrieved: corrected");
        mask_injection(&mut original, 0, "original").unwrap();
        mask_injection(&mut corrected, 0, "corrected").unwrap();
        assert_eq!(original, corrected);

        let mut moved = request("correctedRetrieved: ");
        mask_injection(&mut moved, 0, "corrected").unwrap();
        assert_ne!(moved, original);
        assert!(mask_injection(&mut request("unrelated"), 0, "pinned").is_err());
        assert!(mask_injection(&mut request("original"), 1, "original").is_err());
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
            "payload": {"kind": "retrieval", "hits": [{"native_id": "notebook", "text": text}]}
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
            gaps: Vec::new(),
        };
        let evidence = ("normal", &check);
        assert!(
            submitted(&mut tx, &scope, evidence, "notebook", text)
                .await
                .is_ok()
        );
        for (id, body) in [
            ("other", text),
            ("notebook", "The notebook is in locker B."),
        ] {
            assert!(matches!(
                submitted(&mut tx, &scope, evidence, id, body).await,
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
            submitted(&mut tx, &scope, evidence, "notebook", text).await,
            Err(ExperimentError::Invalid(_))
        ));
    }
}
