//! Exercise the bounded contract of the independently owned experiment screen.

mod persistence;

use memscope_core::experiments::{
    ArmVerification, BehaviorGoal, CaptureEnd, CaptureEndGap, CheckEvidence, RegressionEvidence,
    VerificationOutcome, verdict,
};
use memscope_protocol::check::{CheckInputRef, CheckOutcome};
use memscope_protocol::evidence::{EventRef, JournalPosition};
use serde_json::json;

fn evidence(outcome: CheckOutcome) -> CheckEvidence {
    CheckEvidence {
        check_id: "check".into(),
        subject: EventRef {
            source_id: "source".into(),
            event_id: "event".into(),
        },
        input: CheckInputRef {
            id: "input".into(),
            revision: "1".into(),
        },
        through: JournalPosition::try_from("1".to_owned()).expect("valid position"),
        outcome,
        gaps: Vec::new(),
    }
}

fn arm(state: CheckOutcome, behavior: CheckOutcome) -> ArmVerification {
    let source = |id| {
        json!({
            "source_id": id,
            "report": {
                "producer_id": "e5abaecf-98a8-40fe-b480-7c922d129666",
                "producer_epoch": "456e9d8d-d909-4064-aa45-46a88cc25809",
                "last_allocated_sequence": "0",
                "earlier_epochs_omitted": false,
                "known_lost": "0", "unconfirmed": "0", "unsettled": "0", "delivery": "drained",
            },
            "reconciliation": {
                "observed": "1", "missing": "0", "definite_loss_reported": false,
                "unconfirmed_acknowledgement_reported": false, "beyond_end": false,
            },
            "gaps": [],
        })
    };
    let capture: CaptureEnd = serde_json::from_value(json!({
        "through": "2",
        "sources": [source("backend"), source("execution")],
        "report_issues": [], "claim_sha256": "a".repeat(64),
    }))
    .expect("both recorded sources");
    ArmVerification {
        run_id: "run".into(),
        state: evidence(state),
        behavior: evidence(behavior),
        regression: None,
        capture,
    }
}

#[test]
fn a_missing_capture_source_blocks_an_otherwise_passing_experiment() {
    use CheckOutcome::{Satisfied, Violated};
    let control = arm(Violated, Satisfied);
    let mut treatment = arm(Satisfied, Satisfied);
    treatment.capture.sources[0].report = None;
    treatment.capture.sources[0].reconciliation = None;
    treatment.capture.sources[0].gaps = vec![CaptureEndGap::MissingReport];
    assert_eq!(
        verdict(BehaviorGoal::Preservation, Some(&control), Some(&treatment)),
        VerificationOutcome::Inconclusive
    );
    assert_eq!(treatment.state.outcome, Satisfied);
}

#[test]
fn requires_decisive_results_from_both_arms() {
    use CheckOutcome::{Inconclusive, NotApplicable, Satisfied, Violated};
    let control = arm(Violated, Satisfied);
    let treatment = arm(Satisfied, Satisfied);
    assert_eq!(
        verdict(BehaviorGoal::Preservation, Some(&control), Some(&treatment)),
        VerificationOutcome::Passed
    );
    assert_eq!(
        verdict(BehaviorGoal::Preservation, Some(&control), None),
        VerificationOutcome::Inconclusive
    );
    assert_eq!(
        verdict(BehaviorGoal::Preservation, None, Some(&treatment)),
        VerificationOutcome::Inconclusive
    );
    for unresolved in [Inconclusive, NotApplicable] {
        assert_eq!(
            verdict(
                BehaviorGoal::Preservation,
                Some(&control),
                Some(&arm(Satisfied, unresolved))
            ),
            VerificationOutcome::Inconclusive
        );
    }
    assert_eq!(
        verdict(
            BehaviorGoal::Preservation,
            Some(&treatment),
            Some(&treatment)
        ),
        VerificationOutcome::NotMet
    );
    assert_eq!(
        verdict(
            BehaviorGoal::Preservation,
            Some(&control),
            Some(&arm(Satisfied, Violated))
        ),
        VerificationOutcome::NotMet
    );
    let mut gapped = arm(Satisfied, Satisfied);
    gapped
        .behavior
        .gaps
        .push("required capture is unavailable".into());
    assert_eq!(gapped.behavior.outcome, Satisfied);
    assert_eq!(
        verdict(BehaviorGoal::Preservation, Some(&control), Some(&gapped)),
        VerificationOutcome::Inconclusive
    );
}

#[test]
fn behavior_recovery_requires_an_observed_control_failure_and_treatment_success() {
    use CheckOutcome::{Inconclusive, Satisfied, Violated};
    let with_regression = |state, behavior| {
        let mut result = arm(state, behavior);
        result.regression = Some(RegressionEvidence {
            run_id: "normal-run".into(),
            behavior: evidence(Satisfied),
        });
        result
    };
    let repaired = with_regression(Satisfied, Satisfied);
    for (control_behavior, treatment_behavior, expected) in [
        (Violated, Satisfied, VerificationOutcome::Passed),
        (
            Satisfied,
            Satisfied,
            VerificationOutcome::ControlNotReproduced,
        ),
        (Violated, Violated, VerificationOutcome::NotMet),
        (Satisfied, Violated, VerificationOutcome::NotMet),
        (Inconclusive, Satisfied, VerificationOutcome::Inconclusive),
    ] {
        assert_eq!(
            verdict(
                BehaviorGoal::Recovery,
                Some(&with_regression(Violated, control_behavior)),
                Some(&with_regression(Satisfied, treatment_behavior)),
            ),
            expected
        );
    }
    let mut gapped = repaired;
    gapped.capture.sources[0]
        .gaps
        .push(CaptureEndGap::MissingReport);
    assert_eq!(
        verdict(
            BehaviorGoal::Recovery,
            Some(&with_regression(Violated, Violated)),
            Some(&gapped)
        ),
        VerificationOutcome::Inconclusive
    );
    assert_eq!(
        memscope_core::experiments::recovery_stops(
            Some(&with_regression(Violated, Violated)),
            Some(&gapped),
        ),
        [memscope_protocol::finding::InvestigationStop::TreatmentCaptureIncomplete]
    );
    let control = with_regression(Violated, Violated);
    let mut treatment = with_regression(Satisfied, Satisfied);
    treatment.regression.as_mut().unwrap().behavior.outcome = Violated;
    assert_eq!(
        verdict(BehaviorGoal::Recovery, Some(&control), Some(&treatment)),
        VerificationOutcome::NotMet
    );
    treatment.regression = None;
    assert_eq!(
        verdict(BehaviorGoal::Recovery, Some(&control), Some(&treatment)),
        VerificationOutcome::Inconclusive
    );
}

#[test]
fn failed_baseline_and_regression_are_different_explanations() {
    use memscope_core::experiments::recovery_stops;
    use memscope_protocol::check::CheckOutcome::{Satisfied, Violated};
    use memscope_protocol::finding::InvestigationStop as Stop;

    let trial = |state, answer, normal| {
        let mut result = arm(state, answer);
        result.regression = Some(RegressionEvidence {
            run_id: "normal".into(),
            behavior: evidence(normal),
        });
        result
    };
    let control = trial(Violated, Violated, Satisfied);
    let repaired = trial(Satisfied, Satisfied, Satisfied);
    let broken = trial(Violated, Violated, Violated);
    let compare = |a, b| recovery_stops(Some(a), Some(b));
    assert!(compare(&control, &repaired).is_empty());
    assert_eq!(compare(&broken, &repaired), [Stop::BaselineFailed]);
    assert_eq!(
        compare(&control, &broken),
        [Stop::StateNotFixed, Stop::AnswerNotFixed, Stop::Regression]
    );
    assert_eq!(
        compare(&broken, &broken),
        [
            Stop::StateNotFixed,
            Stop::AnswerNotFixed,
            Stop::BaselineFailed
        ]
    );
    assert_eq!(
        compare(&trial(Violated, Satisfied, Satisfied), &repaired),
        [Stop::ImpactNotReproduced]
    );
    assert_eq!(recovery_stops(None, Some(&repaired)), [Stop::Inconclusive]);
}

#[test]
fn undecided_answers_identify_the_copy_and_task_without_reporting_a_failed_edit() {
    use memscope_core::experiments::recovery_stops;
    use memscope_protocol::check::CheckOutcome::{
        Inconclusive, NotApplicable, Satisfied, Violated,
    };
    use memscope_protocol::finding::InvestigationStop as Stop;

    let mut control = arm(Violated, Violated);
    control.regression = Some(RegressionEvidence {
        run_id: "normal".into(),
        behavior: evidence(Satisfied),
    });
    let mut edited = arm(Satisfied, Inconclusive);
    edited.regression = Some(RegressionEvidence {
        run_id: "normal".into(),
        behavior: evidence(NotApplicable),
    });
    assert_eq!(
        recovery_stops(Some(&control), Some(&edited)),
        [
            Stop::TreatmentAffectedAnswerUndetermined,
            Stop::TreatmentNormalAnswerUndetermined,
        ]
    );
}
