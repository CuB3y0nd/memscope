//! Exercise the bounded contract of the independently owned experiment screen.

#[path = "experiment/persistence.rs"]
mod persistence;

use memscope_core::experiments::{ArmVerification, CheckEvidence, VerificationOutcome, verdict};
use memscope_protocol::{CheckOutcome, EventRef, JournalPosition, RuleInputRef};

fn evidence(outcome: CheckOutcome) -> CheckEvidence {
    CheckEvidence {
        check_id: "check".into(),
        subject: EventRef {
            source_id: "source".into(),
            event_id: "event".into(),
        },
        input: RuleInputRef {
            id: "input".into(),
            revision: "1".into(),
        },
        through: JournalPosition::try_from("1".to_owned()).expect("valid position"),
        outcome,
        gaps: Vec::new(),
    }
}

fn arm(state: CheckOutcome, behavior: CheckOutcome) -> ArmVerification {
    ArmVerification {
        run_id: "run".into(),
        state: evidence(state),
        behavior: evidence(behavior),
    }
}

#[test]
fn requires_decisive_results_from_both_arms() {
    use CheckOutcome::{Inconclusive, NotApplicable, Satisfied, Violated};
    let control = arm(Violated, Satisfied);
    let treatment = arm(Satisfied, Satisfied);
    assert_eq!(
        verdict(Some(&control), Some(&treatment)),
        VerificationOutcome::Passed
    );
    assert_eq!(
        verdict(Some(&control), None),
        VerificationOutcome::Inconclusive
    );
    assert_eq!(
        verdict(None, Some(&treatment)),
        VerificationOutcome::Inconclusive
    );
    for unresolved in [Inconclusive, NotApplicable] {
        assert_eq!(
            verdict(Some(&control), Some(&arm(Satisfied, unresolved))),
            VerificationOutcome::Inconclusive
        );
    }
    assert_eq!(
        verdict(Some(&treatment), Some(&treatment)),
        VerificationOutcome::NotMet
    );
    assert_eq!(
        verdict(Some(&control), Some(&arm(Satisfied, Violated))),
        VerificationOutcome::NotMet
    );
    let mut gapped = arm(Satisfied, Satisfied);
    gapped
        .behavior
        .gaps
        .push("required capture is unavailable".into());
    assert_eq!(gapped.behavior.outcome, Satisfied);
    assert_eq!(
        verdict(Some(&control), Some(&gapped)),
        VerificationOutcome::Inconclusive
    );
}
