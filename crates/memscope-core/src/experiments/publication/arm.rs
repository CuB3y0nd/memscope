//! Project the authorized checks of one isolated copy into a public report.
//!
//! Reopen the actual check results at one consistent cut. Never send the
//! caller a private reference, stream identity or connection to that copy.

use memscope_protocol::check::CheckOutcome;
use memscope_protocol::experiment::{
    BehaviorGoal, ComparedObservation, ExperimentArm, ExperimentCheck, VerificationOutcome,
};
use memscope_protocol::observation::{Observation, ObservationEvent};
use sqlx::{PgConnection, Postgres, Transaction};

use crate::experiments::{
    Arm, ArmVerification, CaptureEndGap, CaptureReportIssue, CheckEvidence, CheckPlan,
    ExperimentAdmission, ExperimentError, JournalAdmission, evidence, journal_scope, same_scope,
};

/// Retain the same read snapshot for each isolated arm's metadata and checks.
pub(super) async fn read(
    pool: &sqlx::PgPool,
) -> Result<Transaction<'_, Postgres>, ExperimentError> {
    let mut tx = pool.begin().await?;
    sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        .execute(&mut *tx)
        .await?;
    Ok(tx)
}

/// Project only checked, still authorized evidence in the exact admitted arm.
pub(super) async fn project(
    tx: &mut Transaction<'_, Postgres>,
    admission: &ExperimentAdmission,
    arm: Arm,
    retained: Option<&ArmVerification>,
    outcome: VerificationOutcome,
) -> Result<Option<ExperimentArm>, ExperimentError> {
    let (plan, scope) = arm.select(admission);
    if !same_scope(scope, &journal_scope(tx).await?) {
        return Err(ExperimentError::NotFound);
    }
    evidence::validate_checks(tx, plan, scope, false).await?;
    let Some(retained) = retained else {
        return Ok(None);
    };
    let expected_state = if matches!(arm, Arm::Control) {
        CheckOutcome::Violated
    } else {
        CheckOutcome::Satisfied
    };
    let expected_behavior = match (arm, admission.plan.behavior_goal) {
        (Arm::Control, BehaviorGoal::Recovery)
            if outcome != VerificationOutcome::StateCorrectionVerified =>
        {
            CheckOutcome::Violated
        }
        _ => CheckOutcome::Satisfied,
    };
    let state = visible_check(
        tx,
        &plan.state,
        &scope.backend_source,
        scope,
        &retained.state,
        expected_state,
    )
    .await?;
    let mut behavior = visible_check(
        tx,
        &plan.behavior,
        &scope.execution_source,
        scope,
        &retained.behavior,
        expected_behavior,
    )
    .await?;
    if admission.plan.behavior_goal == BehaviorGoal::Recovery {
        behavior.actual = match arm {
            Arm::Control => match retained.behavior.faults_match(true) {
                Some(true) => CheckOutcome::Violated,
                Some(false) => CheckOutcome::Satisfied,
                None => CheckOutcome::Inconclusive,
            },
            Arm::Treatment => retained.behavior.corrected_answer(),
        };
        if matches!(arm, Arm::Control) {
            // Overall correctness is separate from reproduction on the original copy.
            behavior.gaps.clear();
            if behavior.actual == CheckOutcome::Inconclusive {
                behavior.gaps.push(
                    "The reviewer could not establish whether the targeted fault occurred.".into(),
                );
            }
        }
    }
    let regression = match (&plan.regression, &retained.regression) {
        (Some(normal), Some(observed)) => Some(
            visible_check(
                tx,
                &normal.behavior,
                &scope.execution_source,
                scope,
                &observed.behavior,
                CheckOutcome::Satisfied,
            )
            .await?,
        ),
        (None, None) => None,
        _ => return Err(ExperimentError::NotFound),
    };
    let missing_report = retained
        .capture
        .report_issues
        .contains(&CaptureReportIssue::MissingFrame);
    let capture_gaps = retained
        .capture
        .report_issues
        .iter()
        .map(|issue| match issue {
            CaptureReportIssue::MissingFrame => {
                "The run did not confirm that recording had finished.".to_owned()
            }
            CaptureReportIssue::InvalidFrame => {
                "The capture completion report was invalid.".to_owned()
            }
            CaptureReportIssue::UnregisteredSource => {
                "A capture report named an unregistered source.".to_owned()
            }
        })
        .chain(
            ["Memory backend", "Agent execution"]
                .into_iter()
                .zip(&retained.capture.sources)
                .flat_map(|(role, source)| {
                    source
                        .gaps
                        .iter()
                        .filter(move |gap| !missing_report || **gap != CaptureEndGap::MissingReport)
                        .map(move |gap| format!("{role}: {}", capture_gap(*gap)))
                }),
        )
        .collect();
    Ok(Some(ExperimentArm {
        state,
        behavior,
        regression,
        capture_gaps,
    }))
}

/// Human-readable capture limits without the private stream identifiers.
fn capture_gap(gap: CaptureEndGap) -> &'static str {
    match gap {
        CaptureEndGap::MissingReport => "no completion report arrived.",
        CaptureEndGap::UnavailableReport => "the final report was unavailable.",
        CaptureEndGap::IncompleteReport => "the report did not establish settled capture.",
        CaptureEndGap::StreamMismatch => "the recorded stream did not match this run.",
        CaptureEndGap::SequenceGap => "recorded observations and reports did not reconcile.",
        CaptureEndGap::IncompleteContent => "captured content was incomplete.",
    }
}

/// Project the original public check and confirmed subject without copying arm bodies.
async fn visible_check(
    tx: &mut PgConnection,
    plan: &CheckPlan,
    source: &str,
    scope: &JournalAdmission,
    retained: &CheckEvidence,
    expected: CheckOutcome,
) -> Result<ExperimentCheck, ExperimentError> {
    let current = evidence::check(tx, plan, source, &retained.check_id, scope).await?;
    if current != *retained {
        return Err(ExperimentError::NotFound);
    }
    let (check_name, explanation) = crate::checks::visible_check(tx, &plan.check).await?;
    let (_, value) = evidence::observation(tx, &current.subject, &current, scope).await?;
    let observation: Observation = serde_json::from_value(value)?;
    let observed = match observation.payload {
        ObservationEvent::StateObserved {
            members: Some(members),
            ..
        } => ComparedObservation::MemorySnapshot {
            memories: members.len(),
        },
        ObservationEvent::TaskResult { outcome, .. } => ComparedObservation::TaskResult { outcome },
        _ => return Err(ExperimentError::NotFound),
    };
    Ok(ExperimentCheck {
        check_id: current.check_id,
        check: plan.check.clone(),
        check_name,
        explanation,
        observed,
        through: current.through,
        expected,
        actual: current.outcome,
        gaps: current.gaps,
    })
}
