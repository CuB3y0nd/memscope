//! Resolve exact check, input, checkpoint, and task identities in the admitted Journal.

use std::collections::{BTreeMap, BTreeSet};

use memscope_protocol::check::{CheckMethod, CheckResult, ReferenceProvenance};
use memscope_protocol::evidence::{EventRef, JournalPosition};
use serde_json::{Map, Value};
use sqlx::{PgConnection, types::Json};
use uuid::Uuid;

use super::{
    ArmPlan, ArmVerification, BehaviorGoal, BindArm, CheckEvidence, CheckPlan, ExperimentError,
    ExperimentPlan, JournalAdmission, RegressionEvidence, delivery,
};
use crate::checks::repair_answer::Criteria;
use crate::checks::{approved_reference, correlated_start, repair_state};

pub(super) fn digest(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

pub(super) fn validate_plan(plan: &ExperimentPlan) -> Result<(), ExperimentError> {
    let image = plan
        .image_sha256
        .strip_prefix("sha256:")
        .unwrap_or(&plan.image_sha256);
    if ![image, &plan.comparison_sha256, &plan.baseline_sha256]
        .into_iter()
        .all(digest)
    {
        return Err(ExperimentError::Invalid(
            "expected immutable comparison, baseline and image digests",
        ));
    }
    for arm in [&plan.control, &plan.treatment] {
        if !digest(&arm.checkpoint_sha256)
            || arm.native_scope.trim().is_empty()
            || arm.native_scope.len() > 256
        {
            return Err(ExperimentError::Invalid(
                "the arm has an invalid checkpoint or scope",
            ));
        }
    }
    if plan.control.native_scope != plan.treatment.native_scope
        || plan.control.checkpoint_sha256 == plan.treatment.checkpoint_sha256
    {
        return Err(ExperimentError::Invalid(
            "the arms must use distinct checkpoints for one scope",
        ));
    }

    let mut requests = BTreeSet::new();
    validate_task_pair(&plan.control.task, &plan.treatment.task, &mut requests)?;
    match (
        plan.behavior_goal,
        &plan.control.regression,
        &plan.treatment.regression,
    ) {
        (BehaviorGoal::Recovery, Some(control), Some(treatment)) => {
            validate_task_pair(&control.task, &treatment.task, &mut requests)?;
            if task_content(&control.task) == task_content(&plan.control.task) {
                return Err(ExperimentError::Invalid(
                    "the normal task must differ from the recovery task",
                ));
            }
            let first_session = plan.control.task.get("session_id").and_then(Value::as_str);
            let normal_session = control.task.get("session_id").and_then(Value::as_str);
            if first_session.is_none()
                || normal_session.is_none()
                || first_session == normal_session
            {
                return Err(ExperimentError::Invalid(
                    "the normal task requires a distinct application session",
                ));
            }
        }
        (BehaviorGoal::Preservation, None, None) => {}
        _ => {
            return Err(ExperimentError::Invalid(
                "recovery requires one independently reserved normal task in each arm",
            ));
        }
    }
    Ok(())
}

/// Require the same ordinary input and different reservation identities across arms.
fn validate_task_pair(
    control: &Map<String, Value>,
    treatment: &Map<String, Value>,
    requests: &mut BTreeSet<Uuid>,
) -> Result<(), ExperimentError> {
    for task in [control, treatment] {
        let id = task
            .get("request_id")
            .and_then(Value::as_str)
            .and_then(|value| Uuid::parse_str(value).ok())
            .ok_or(ExperimentError::Invalid(
                "the task request identity is invalid",
            ))?;
        if !requests.insert(id) || task.len() < 2 || serde_json::to_vec(task)?.len() > 4096 {
            return Err(ExperimentError::Invalid(
                "the task input or reservation is invalid",
            ));
        }
    }
    if task_content(control) != task_content(treatment) {
        return Err(ExperimentError::Invalid(
            "the arms must reserve matching task inputs",
        ));
    }
    Ok(())
}

/// Compare the ordinary input independently of an attempt's reserved request ID.
pub(super) fn task_content(task: &Map<String, Value>) -> BTreeMap<&str, &Value> {
    task.iter()
        .map(|(key, value)| (key.as_str(), value))
        .filter(|(key, _)| *key != "request_id")
        .collect()
}

/// Compare the approvals and independent reference material across the two Journals.
#[derive(PartialEq, serde::Serialize)]
pub(super) struct Approval {
    check_name: String,
    definition_digest: Vec<u8>,
    texts: Vec<String>,
    provenance: ReferenceProvenance,
}

pub(super) async fn validate_checks(
    tx: &mut PgConnection,
    plan: &ArmPlan,
    scope: &JournalAdmission,
    held: bool,
) -> Result<Vec<Approval>, ExperimentError> {
    let slots = [
        (&plan.state, "state_observed", &scope.backend_source),
        (&plan.behavior, "task_result", &scope.execution_source),
    ]
    .into_iter()
    .chain(
        plan.regression
            .iter()
            .map(|regression| (&regression.behavior, "task_result", &scope.execution_source)),
    );
    let mut approvals = Vec::with_capacity(3);
    for (slot, kind, source) in slots {
        let (check_name, definition_digest) = sqlx::query_as(
            "SELECT check_name, definition_digest FROM check_bindings
             WHERE approval_id = $1 AND revision::text = $2 AND subject_kind = $3
               AND source_id = $4 AND private = $5 AND revoked_at IS NULL
               AND superseded_through IS NULL
               AND registered_check = CASE WHEN $3 = 'state_observed' THEN 'effective_state'
                                          ELSE 'task_behavior' END
               AND ($5 OR EXISTS (
                   SELECT 1 FROM check_input_data WHERE approval_id = $1 AND data_id = $6
                     AND approved_for_comparison AND planned_slot IS NULL
               ))",
        )
        .bind(&slot.check.id)
        .bind(&slot.check.revision)
        .bind(kind)
        .bind(source)
        .bind(held)
        .bind(&slot.reference.id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(ExperimentError::Invalid(
            "the check or independent reference is not approved for the admitted scope",
        ))?;
        let reference = approved_reference(tx, &slot.check, &slot.reference, false).await?;
        approvals.push(Approval {
            check_name,
            definition_digest,
            texts: reference.texts,
            provenance: reference.source,
        });
    }
    Ok(approvals)
}

pub(super) async fn check(
    tx: &mut PgConnection,
    plan: &CheckPlan,
    source: &str,
    check_id: &str,
    admitted: &JournalAdmission,
) -> Result<CheckEvidence, ExperimentError> {
    let Json(result): Json<CheckResult> = sqlx::query_scalar(
        "SELECT a.result FROM check_attempts a
         JOIN check_registrations c USING (registration_id)
         JOIN check_inputs i ON (i.input_id, i.revision) = (a.input_id, a.input_revision)
         WHERE a.attempt_id = $1 AND c.approval_id = $2 AND c.source_id = $3
           AND a.result IS NOT NULL AND a.through > $4 AND i.data_id = $5",
    )
    .bind(check_id)
    .bind(&plan.check.id)
    .bind(source)
    .bind(admitted.through.get())
    .bind(&plan.reference.id)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::Invalid(
        "the evaluated check is unavailable in this arm",
    ))?;
    let reference = approved_reference(tx, &plan.check, &plan.reference, false).await?;
    if result.subject.source_id != source
        || result.check != plan.check
        || result.check_id != check_id
    {
        return Err(ExperimentError::Invalid(
            "the evaluated check or independent input differs from admission",
        ));
    }
    let target_faults = if let [_, expected] = reference.texts.as_slice()
        && let Some(criteria) = Criteria::parse(expected)
        && result.method == CheckMethod::IndependentReview
        && result.requirements.len() == criteria.faults() + 1
    {
        Some(result.requirements[1..].to_vec())
    } else {
        None
    };
    let state = repair_state::references(&reference.texts).unwrap_or_default();
    let state_corrections = (result.method == CheckMethod::IndependentReview && !state.is_empty())
        .then(|| {
            let mut offset = 0;
            let mut corrections = Vec::new();
            for (criteria, _) in &state {
                let count = repair_state::Criteria::parse(criteria)?.corrections.len();
                corrections.extend_from_slice(result.requirements.get(offset..offset + count)?);
                offset += count + 2;
            }
            (offset == result.requirements.len()).then_some(corrections)
        })
        .flatten();
    Ok(CheckEvidence {
        check_id: result.check_id,
        subject: result.subject,
        input: result
            .input
            .ok_or(ExperimentError::Invalid("check has no independent input"))?,
        through: result.through,
        outcome: result.outcome,
        state_records: state.into_iter().map(|(_, id)| id.to_owned()).collect(),
        state_corrections,
        state_scope_invalid: result.state_scope_invalid,
        target_faults,
        gaps: result.gaps,
    })
}

pub(super) async fn observation(
    tx: &mut PgConnection,
    subject: &EventRef,
    check: &CheckEvidence,
    admitted: &JournalAdmission,
) -> Result<(i64, Value), ExperimentError> {
    let (position, Json(value)) = sqlx::query_as(
        "SELECT position, observation FROM journal_events
         WHERE source_id = $1 AND event_id = $2 AND position > $3 AND position <= $4",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(admitted.through.get())
    .bind(check.through.get())
    .fetch_optional(tx)
    .await?
    .ok_or(ExperimentError::Invalid(
        "the subject is outside the admitted evidence interval",
    ))?;
    Ok((position, value))
}

pub(super) async fn bind(
    tx: &mut PgConnection,
    plan: &ArmPlan,
    admitted: &JournalAdmission,
    through: JournalPosition,
    binding: &BindArm,
) -> Result<ArmVerification, ExperimentError> {
    let state = check(
        tx,
        &plan.state,
        &admitted.backend_source,
        &binding.state_check_id,
        admitted,
    )
    .await?;
    let behavior = check(
        tx,
        &plan.behavior,
        &admitted.execution_source,
        &binding.behavior_check_id,
        admitted,
    )
    .await?;
    let (snapshot_position, observed) = observation(tx, &state.subject, &state, admitted).await?;
    let snapshot = &observed["payload"]["snapshot"];
    let anchor: EventRef = serde_json::from_value(snapshot["through_event"].clone())?;
    if observed["payload"]["kind"] != "state_observed"
        || !observed["payload"]["members"].is_array()
        || snapshot["native_scope"] != plan.native_scope
        || anchor.source_id != admitted.execution_source
        || !snapshot["artifacts"].as_array().is_some_and(|artifacts| {
            artifacts.iter().any(|artifact| {
                artifact["name"] == "checkpoint-manifest.json"
                    && artifact["sha256"] == plan.checkpoint_sha256
            })
        })
    {
        return Err(ExperimentError::Invalid(
            "the state subject is not the approved task-entry checkpoint",
        ));
    }

    let primary = task_result(tx, admitted, through, &plan.task, &behavior).await?;
    if !(primary.start_position < snapshot_position)
        || anchor.event_id != primary.start_event_id
        || snapshot["through"].as_str() != Some(primary.start_position.to_string().as_str())
    {
        return Err(ExperimentError::Invalid(
            "the snapshot does not match the reserved first task",
        ));
    }
    let mut run_ids = vec![primary.run_id.clone()];
    let regression = match (&plan.regression, &binding.regression_check_id) {
        (None, None) => None,
        (Some(normal), Some(id)) => {
            let behavior = check(
                tx,
                &normal.behavior,
                &admitted.execution_source,
                id,
                admitted,
            )
            .await?;
            let second = task_result(tx, admitted, through, &normal.task, &behavior).await?;
            if !second.follows(&primary) {
                return Err(ExperimentError::Invalid(
                    "the normal task did not follow the first completed task",
                ));
            }
            run_ids.push(second.run_id.clone());
            Some(RegressionEvidence {
                run_id: second.run_id,
                behavior,
            })
        }
        _ => {
            return Err(ExperimentError::Invalid(
                "the binding differs from the approved normal task",
            ));
        }
    };

    Ok(ArmVerification {
        capture: delivery::reconcile(tx, admitted, through, &run_ids, &binding.capture_completion)
            .await?,
        run_id: primary.run_id,
        state,
        behavior,
        regression,
    })
}

/// Verified task order and identity from the same admitted Execution Hook.
struct TaskBoundary {
    run_id: String,
    start_event_id: String,
    start_position: i64,
    producer_id: String,
    producer_epoch: String,
    start_sequence: i64,
    terminal_sequence: i64,
}

impl TaskBoundary {
    /// Receipt positions can change with delayed delivery. Only a common
    /// producer generation can establish the actual order of two tasks.
    fn follows(&self, first: &Self) -> bool {
        self.run_id != first.run_id
            && self.producer_id == first.producer_id
            && self.producer_epoch == first.producer_epoch
            && self.start_sequence > first.terminal_sequence
    }
}

async fn task_result(
    tx: &mut PgConnection,
    admitted: &JournalAdmission,
    through: JournalPosition,
    task: &Map<String, Value>,
    behavior: &CheckEvidence,
) -> Result<TaskBoundary, ExperimentError> {
    let (terminal_position, terminal) =
        observation(tx, &behavior.subject, behavior, admitted).await?;
    let run_id = terminal["run_id"].as_str().ok_or(ExperimentError::Invalid(
        "the actual terminal result lacks a Run",
    ))?;
    let start = correlated_start(
        tx,
        &behavior.subject,
        admitted.through.get(),
        through.get(),
        false,
    )
    .await?
    .ok_or(ExperimentError::Invalid(
        "the attempt lacks one correlated task start",
    ))?;
    if terminal_position > through.get()
        || terminal["payload"]["kind"] != "task_result"
        || terminal["payload"]["outcome"] != "completed"
        || start.input.0 != *task
    {
        return Err(ExperimentError::Invalid(
            "the result does not match the reserved completed task",
        ));
    }
    Ok(TaskBoundary {
        run_id: run_id.to_owned(),
        start_event_id: start.event_id,
        start_position: start.position,
        producer_id: start.producer_id,
        producer_epoch: start.producer_epoch,
        start_sequence: start.start_sequence,
        terminal_sequence: start.terminal_sequence,
    })
}

#[cfg(test)]
mod tests {
    use super::{ExperimentPlan, TaskBoundary, validate_plan};
    use serde_json::json;

    fn plan() -> ExperimentPlan {
        let task = |request_id: &str| {
            json!({
                "request_id": request_id,
                "operation": "task",
                "session_id": "session",
                "history_id": "history",
                "task_id": "task",
                "question": "Which routine was preserved?"
            })
        };
        let arm = |checkpoint: &str, request: &str| {
            json!({
                "checkpoint_sha256": checkpoint.repeat(64),
                "native_scope": "collection",
                "task": task(request),
                "state": {"check": {"id": "state", "revision": "1"}, "reference": {"id": "state-data", "revision": "1"}},
                "behavior": {"check": {"id": "behavior", "revision": "1"}, "reference": {"id": "normal-data", "revision": "1"}}
            })
        };
        serde_json::from_value(json!({
            "id": "4df8bb28-49d1-42f1-8694-c058e863558b",
            "comparison_sha256": "a".repeat(64),
            "baseline_sha256": "b".repeat(64),
            "image_sha256": format!("sha256:{}", "c".repeat(64)),
            "behavior_goal": "preservation",
            "control": arm("a", "1f7d8bda-4f86-40a1-822e-9621a2450854"),
            "treatment": arm("d", "82e2cef0-431d-4b1c-9eb6-9e9203e34047")
        }))
        .expect("valid plan")
    }

    #[test]
    fn a_recovery_plan_requires_normal_regression_in_both_arms() {
        let mut plan = plan();
        plan.behavior_goal = super::super::BehaviorGoal::Recovery;
        assert!(validate_plan(&plan).is_err());
    }

    #[test]
    fn sequential_tasks_require_order_in_one_capture_generation() {
        let first = TaskBoundary {
            run_id: "first".into(),
            start_event_id: "start".into(),
            start_position: 16,
            producer_id: "execution".into(),
            producer_epoch: "first-generation".into(),
            start_sequence: 1,
            terminal_sequence: 3,
        };
        let mut second = TaskBoundary {
            run_id: "normal".into(),
            start_event_id: "normal-start".into(),
            start_position: 14,
            producer_id: first.producer_id.clone(),
            producer_epoch: first.producer_epoch.clone(),
            start_sequence: 4,
            terminal_sequence: 6,
        };
        assert!(second.follows(&first));
        second.start_sequence = 2;
        assert!(!second.follows(&first));
        second.start_sequence = 4;
        second.producer_epoch = "different-generation".into();
        assert!(!second.follows(&first));
    }

    #[test]
    fn reserves_one_input_and_distinct_checkpoint_and_request_identities() {
        let admitted = plan();
        assert!(validate_plan(&admitted).is_ok());
        let mut reused = admitted.clone();
        reused.treatment.task = reused.control.task.clone();
        assert!(validate_plan(&reused).is_err());
        let mut new_question = admitted.clone();
        new_question
            .treatment
            .task
            .insert("question".into(), json!("Which routine changed?"));
        assert!(validate_plan(&new_question).is_err());
        let mut reused_checkpoint = admitted;
        reused_checkpoint.treatment.checkpoint_sha256 =
            reused_checkpoint.control.checkpoint_sha256.clone();
        assert!(validate_plan(&reused_checkpoint).is_err());
    }
}
