//! Bind a published comparison to the current approved Finding and task.
//!
//! The publication transaction takes the same lock as revocation. Both
//! initial admission and publication must independently verify the scope.

use memscope_protocol::check::CheckResult;
use serde_json::{Map, Value};
use sqlx::{PgConnection, types::Json};
use uuid::Uuid;

use crate::checks::correlated_start;
use crate::experiments::{ExperimentError, ExperimentPlan, evidence};

/// Resolve an explicitly authorized applicable public Finding with its check.
pub(crate) async fn current_finding(
    tx: &mut PgConnection,
    id: &str,
    revision: i64,
) -> Result<(Uuid, CheckResult, String, Vec<u8>), ExperimentError> {
    // Corrections and revocations take this same binding lock. Read the
    // current revision in a new statement after any competing edit commits.
    let approval_id: String = sqlx::query_scalar(
        "SELECT b.approval_id FROM finding_revisions f
         JOIN check_attempts a ON a.attempt_id = f.check_id
         JOIN check_registrations r USING (registration_id)
         JOIN check_bindings b USING (approval_id)
         WHERE f.finding_id = $1 AND f.revision = $2 AND NOT b.private
         FOR SHARE OF b",
    )
    .bind(id)
    .bind(revision)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::NotFound)?;
    let (journal, Json(result), kind, digest) =
        sqlx::query_as::<_, (Uuid, Json<CheckResult>, String, Vec<u8>)>(
            "SELECT c.identity, f.result, b.subject_kind, b.definition_digest
             FROM public_finding_revisions f
             JOIN check_bindings b ON b.approval_id = f.result #>> '{check,id}'
             CROSS JOIN journal_cursor c
             WHERE f.finding_id = $1 AND f.revision = $2 AND b.approval_id = $3
               AND f.current AND c.singleton",
        )
        .bind(id)
        .bind(revision)
        .bind(approval_id)
        .fetch_optional(tx)
        .await?
        .ok_or(ExperimentError::NotFound)?;
    Ok((journal, result, kind, digest))
}

/// Bind the real origin task and its native scope at the Finding's knowledge cut.
/// Check text alone does not identify which task, history or state was observed.
pub(super) async fn verify_workload(
    tx: &mut PgConnection,
    result: &CheckResult,
    kind: &str,
    plan: &ExperimentPlan,
) -> Result<(), ExperimentError> {
    let actual = if kind == "state_observed" {
        sqlx::query_scalar::<_, Json<Map<String, Value>>>(
            "SELECT CASE WHEN (entry.observation #>> '{payload,input,text}') IS JSON OBJECT WITH UNIQUE KEYS
                         THEN (entry.observation #>> '{payload,input,text}')::jsonb END
             FROM journal_events anchor
             JOIN journal_events entry
               ON entry.source_id = anchor.observation #>> '{payload,snapshot,through_event,source_id}'
              AND entry.event_id = anchor.observation #>> '{payload,snapshot,through_event,event_id}'
             JOIN journal_sources source ON source.source_id = entry.source_id
             WHERE anchor.source_id = $1 AND anchor.event_id = $2 AND anchor.position <= $3
               AND anchor.observation #>> '{payload,kind}' = 'state_observed'
               AND anchor.observation #>> '{payload,snapshot,native_scope}' = $4
               AND jsonb_typeof(anchor.observation #> '{payload,members}') = 'array'
               AND entry.position < anchor.position
               AND entry.position::text = anchor.observation #>> '{payload,snapshot,through}'
               AND source.kind = 'execution' AND entry.observation #>> '{payload,kind}' = 'task_started'
               AND entry.observation #>> '{payload,input,status}' = 'available'
               AND (entry.observation #>> '{payload,input,text}') IS JSON OBJECT WITH UNIQUE KEYS",
        )
        .bind(&result.subject.source_id)
        .bind(&result.subject.event_id)
        .bind(result.through.get())
        .bind(&plan.control.native_scope)
        .fetch_optional(&mut *tx)
        .await?
        .map(|input| input.0)
    } else {
        let Some(entry) =
            correlated_start(tx, &result.subject, 0, result.through.get(), false).await?
        else {
            return Err(ExperimentError::Invalid(
                "the Finding lacks a verified original task",
            ));
        };
        let scope_matches: bool = sqlx::query_scalar(
            "SELECT EXISTS (
                 SELECT 1 FROM journal_events anchor
                 JOIN journal_sources source USING (source_id)
                 WHERE source.kind = 'backend'
                   AND anchor.observation #>> '{payload,kind}' = 'state_observed'
                   AND anchor.observation #>> '{payload,snapshot,native_scope}' = $1
                   AND jsonb_typeof(anchor.observation #> '{payload,members}') = 'array'
                   AND anchor.observation #>> '{payload,snapshot,through_event,source_id}' = $2
                   AND anchor.observation #>> '{payload,snapshot,through_event,event_id}' = $3
                   AND anchor.observation #>> '{payload,snapshot,through}' = $4
                   AND anchor.position > $5 AND anchor.position <= $6
             )",
        )
        .bind(&plan.control.native_scope)
        .bind(&result.subject.source_id)
        .bind(&entry.event_id)
        .bind(entry.position.to_string())
        .bind(entry.position)
        .bind(result.through.get())
        .fetch_one(&mut *tx)
        .await?;
        scope_matches.then_some(entry.input.0)
    };
    if actual.as_ref().is_none_or(|input| {
        evidence::task_content(input) != evidence::task_content(&plan.control.task)
    }) {
        return Err(ExperimentError::Invalid(
            "the comparison does not match the Finding's original task and native scope",
        ));
    }
    Ok(())
}
