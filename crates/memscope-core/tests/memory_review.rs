//! Exposure, use and recovery have separate evidence requirements.

use memscope_core::reviews::assess;
use memscope_protocol::review::{AnswerVerdict, Fidelity, MemoryReview};
use memscope_protocol::review::{RepairOutcome, SubmittedMemory};
use serde_json::json;

/// Exercise the same independent criteria on two differently worded questions.
fn reviewed() -> MemoryReview {
    let response = |input: &str, verdict: &str| {
        json!({
            "returned_positions": [1],
            "submitted": [{"position": 1, "text": input}],
            "answer": "A recorded answer",
            "verdict": verdict,
            "basis": "An independent review of the actual answer."
        })
    };
    let trial = |question: &str| {
        json!({
            "primary": {
                "question": question,
                "control": response("A firm plan", "distorted"),
                "treatment": response("A suggested option", "supported")
            },
            "normal": {
                "question": "Who attended?",
                "control": response("A firm plan", "supported"),
                "treatment": response("A suggested option", "supported")
            }
        })
    };
    serde_json::from_value(json!({
        "title": "A suggestion became a firm plan",
        "passages": [{"role": "user", "text": "I might attend."}],
        "stored": "A firm plan",
        "verdict": "distorted",
        "basis": "Attendance was undecided.",
        "comparison": {
            "replacement": "A suggested option",
            "trials": [trial("What came up?"), trial("What did we discuss?")]
        }
    }))
    .unwrap()
}

/// Same words from a different record never establish exposure. Multiple
/// insertions of one retrieved record still count as a single task.
#[test]
fn count_tasks_with_a_matching_occurrence() {
    let mut review = reviewed();
    let trials = &mut review.comparison.as_mut().unwrap().trials;
    trials[0].primary.control.submitted[0].position = 0;
    trials[1].primary.control.submitted.push(SubmittedMemory {
        position: 1,
        text: "A firm plan".into(),
    });
    let effect = assess(&review).unwrap();
    assert_eq!((effect.tested, effect.exposed, effect.repeated), (2, 1, 1));
    assert_eq!(effect.repair, RepairOutcome::NotExercised);
}

/// Bound the summary by encoded size even for non-ASCII titles.
#[test]
fn measure_title_in_utf8_bytes() {
    let mut review = reviewed();
    review.title = "忆".repeat(66) + "AB";
    assert_eq!(review.title.len(), 200);
    assert!(assess(&review).is_ok());
    review.title.push('x');
    assert!(assess(&review).is_err());
}

/// An ambiguous assessment takes precedence over a failed normal task
/// regardless of which wording was executed first.
#[test]
fn preserve_uncertainty_across_trial_order() {
    let mut review = reviewed();
    let trials = &mut review.comparison.as_mut().unwrap().trials;
    trials[0].normal.control.verdict = AnswerVerdict::OtherFailure;
    trials[1].primary.treatment.verdict = AnswerVerdict::Inconclusive;
    assert_eq!(assess(&review).unwrap().repair, RepairOutcome::Inconclusive);
    review.comparison.as_mut().unwrap().trials.reverse();
    assert_eq!(assess(&review).unwrap().repair, RepairOutcome::Inconclusive);
}

/// The trial is invalid if two excerpts disagree about the same position,
/// including a different hit whose text is not the subject of the experiment.
#[test]
fn reject_contradictory_excerpts_and_duplicate_wordings() {
    let mut review = reviewed();
    let trial = &mut review.comparison.as_mut().unwrap().trials[0];
    let control = &mut trial.primary.control;
    control.submitted[0].position = 0;
    control.submitted.push(SubmittedMemory {
        position: 0,
        text: "Something else".into(),
    });
    assert!(assess(&review).is_err());
    let mut review = reviewed();
    review.comparison.as_mut().unwrap().trials[1]
        .primary
        .question = " WHAT   came up? ".into();
    assert!(assess(&review).is_err());
    let mut review = reviewed();
    review.comparison.as_mut().unwrap().trials[0]
        .primary
        .treatment
        .submitted[0]
        .text = "A firm plan".into();
    assert!(assess(&review).is_err());
}

/// A better answer is insufficient if the corrected statement disappeared,
/// the original risk is uncertain, or an independent normal task failed.
#[test]
fn require_stable_recovery_and_preservation() {
    let mut review = reviewed();
    assert_eq!(assess(&review).unwrap().repair, RepairOutcome::Recovered);
    review.comparison.as_mut().unwrap().trials[1]
        .normal
        .control
        .verdict = AnswerVerdict::OtherFailure;
    let failed = assess(&review).unwrap();
    assert_eq!(failed.repeated, 2);
    assert_eq!(failed.repair, RepairOutcome::NotPreserved);
    review.comparison.as_mut().unwrap().trials[0]
        .primary
        .treatment
        .returned_positions
        .clear();
    assert_eq!(assess(&review).unwrap().repair, RepairOutcome::NotExercised);
    review.verdict = Fidelity::Inconclusive;
    let unclear = assess(&review).unwrap();
    assert_eq!(unclear.repeated, 0);
    assert_eq!(unclear.repair, RepairOutcome::Inconclusive);
}
