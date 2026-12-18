//! Exercise review qualification, ordered occurrences and required evidence.

use super::*;
use crate::evidence::extraction::{InputRole, InputSlot};
use crate::journal::{BackendObservation, BackendProfile};
use memscope_protocol::check::{CheckInputDataRef, ReferenceProvenance};

/// A complete independent collection with fixed provenance.
fn reference(texts: &[&str]) -> ApprovedReference {
    ApprovedReference {
        data: CheckInputDataRef {
            id: "approved".into(),
            revision: "1".into(),
        },
        texts: texts.iter().copied().map(str::to_owned).collect(),
        source: ReferenceProvenance::Attestation { note: None },
    }
}

/// Build an independent review of the exact original positions.
fn review(holds: Option<bool>, witnesses: &[usize]) -> VerifiedDecision {
    VerifiedDecision {
        holds,
        witnesses: witnesses.to_vec(),
        basis: "Compared each source occurrence.".into(),
    }
}

#[test]
fn source_fidelity_needs_both_capture_boundaries_and_a_qualified_request_reader() {
    let profile = Profile::from(CheckPreset::SourceFidelity);
    let mut backend = BackendProfile {
        adapter: "mem0".into(),
        version: "2.2.1".into(),
        configuration: Default::default(),
        observations: vec![BackendObservation::Write],
    };
    assert!(!profile.supported(None, true));
    assert!(!profile.supported(Some(&backend), true));
    backend.observations.push(BackendObservation::Extract);
    assert!(profile.supported(Some(&backend), false));
    backend.version = "unqualified".into();
    assert!(!profile.supported(Some(&backend), true));
}

#[test]
fn preserves_repeated_source_occurrences_in_preview_and_review() {
    let observed: Observation = serde_json::from_value(serde_json::json!({
        "event_id": "write",
        "payload": {"kind": "mutation", "native_id": "native", "change": "write"}
    }))
    .unwrap();
    let subject = EventRef {
        source_id: "source".into(),
        event_id: "write".into(),
    };
    let conversation = |text: &str| InputSlot {
        role: InputRole::Conversation,
        text: text.into(),
    };
    let evidence = Evidence::Write(WriteEvidence {
        extraction: EventRef {
            source_id: "source".into(),
            event_id: "extract".into(),
        },
        claim: "The user booked a train ticket.".into(),
        slots: vec![
            conversation("I am considering taking the train."),
            conversation("I am considering taking the train."),
            conversation("I have not booked anything."),
        ],
    });
    let profile = Profile::from(CheckPreset::SourceFidelity);
    let assessment = evidence.assess(profile, &CheckQuestion::Preset, None);
    let check = QualifiedCheck {
        scope: SubjectEvidence {
            subject: &subject,
            through: 8,
            observation: &observed,
            input: None,
            data: None,
        },
        evidence,
        assessment,
    };
    let request = SemanticRequest::Entails {
        premises: SemanticText::Collection(vec![
            "New Messages:\nI am considering taking the train.".into(),
            "New Messages:\nI am considering taking the train.".into(),
            "New Messages:\nI have not booked anything.".into(),
        ]),
        claim: "The user booked a train ticket.".into(),
    };
    assert_eq!(check.requests(), std::slice::from_ref(&request));
    let preview = check.preview().unwrap();
    assert_eq!(preview.requests, 1);
    assert_eq!(preview.review_bytes, request.text_bytes());
    assert_eq!(preview.evidence[1].text, preview.evidence[2].text);
    assert_eq!(preview.evidence[1].slot, 0);
    assert_eq!(preview.evidence[2].slot, 1);
    assert_eq!(preview.evidence[3].event.event_id, "extract");
    for (judgment, outcome) in [
        (review(Some(false), &[]), CheckOutcome::Violated),
        (review(Some(true), &[2]), CheckOutcome::Satisfied),
        (review(None, &[]), CheckOutcome::Inconclusive),
    ] {
        let decided = check.decide(&[judgment]).unwrap();
        assert_eq!(decided.outcome, outcome);
        assert_eq!(decided.method, CheckMethod::IndependentReview);
    }
    for invalid in [
        review(Some(true), &[3]),
        review(Some(true), &[1, 1]),
        review(Some(false), &[0]),
        review(Some(true), &[]),
    ] {
        assert!(matches!(
            check.decide(&[invalid]),
            Err(CheckError::InvalidJudgment)
        ));
    }
    assert!(matches!(
        check.decide(&[]),
        Err(CheckError::InvalidJudgment)
    ));
}

#[test]
fn missing_coverage_or_input_cannot_prove_absence() {
    let profile = Profile::from(CheckPreset::ContextCoverage);
    let question = CheckQuestion::Preset;
    let required = reference(&["A required fact"]);
    let empty = reference(&[]);
    let complete = Evidence::Context(vec![]);
    assert!(matches!(
        complete.assess(profile, &question, None),
        Assessment::Inconclusive(_)
    ));
    assert!(matches!(
        Evidence::Missing("partial mapping").assess(profile, &question, Some(&empty)),
        Assessment::Inconclusive(_)
    ));
    assert!(matches!(
        complete.assess(profile, &question, Some(&empty)),
        Assessment::Local(true)
    ));
    assert!(matches!(
        complete.assess(profile, &question, Some(&required)),
        Assessment::Local(false)
    ));
}

#[test]
fn deduplicates_review_requests_without_reordering_hits_or_truncating_a_batch() {
    let profile = Profile::from(CheckPreset::RecallCoverage);
    let facts = reference(&["second", "first", "second"]);
    let complete = Evidence::Recall(vec!["b", "b", "a"]);
    let Assessment::Review(requests) =
        complete.assess(profile, &CheckQuestion::Preset, Some(&facts))
    else {
        panic!("expected a review")
    };
    let expected = ["second", "first"].map(|claim| SemanticRequest::Entails {
        premises: SemanticText::Collection(vec!["b".into(), "b".into(), "a".into()]),
        claim: claim.into(),
    });
    assert_eq!(requests, expected);
    let oversized = "a".repeat(MAX_REVIEW_BYTES / 2);
    let complete = Evidence::Recall(vec![&oversized]);
    assert!(matches!(
        complete.assess(profile, &CheckQuestion::Preset, Some(&facts)),
        Assessment::Inconclusive(_)
    ));
}

#[test]
fn complete_empty_state_keeps_its_own_review_and_custom_criterion() {
    let profile = Profile::from(CheckPreset::EffectiveState);
    let facts = reference(&["The office moved."]);
    let question = CheckQuestion::Custom {
        text: "Does any current address conflict?".into(),
    };
    let Assessment::Review(requests) =
        Evidence::State(vec![]).assess(profile, &question, Some(&facts))
    else {
        panic!("an empty inventory is a real observation")
    };
    assert_eq!(
        requests,
        vec![SemanticRequest::Satisfies {
            actual: SemanticText::Collection(vec![]),
            evidence: facts.texts,
            criterion_name: "current_state".into(),
            criterion: "Does any current address conflict?".into(),
        }]
    );
}
