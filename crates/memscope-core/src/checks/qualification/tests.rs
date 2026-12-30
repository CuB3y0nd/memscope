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
        state_failure: None,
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
            basis_position: None,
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

#[test]
fn a_repair_state_review_cannot_get_its_required_fact_from_a_neighbor() {
    let selected = |id: &str| {
        inventory_evidence(
            Some(vec![
                (
                    Some("neighbor".into()),
                    Some("The pickup requires a seal.".into()),
                ),
                (Some("edited".into()), Some("The pickup is ready.".into())),
            ]),
            Some(vec![("Keep the seal requirement.", id)]),
        )
    };
    let evidence = selected("edited");
    assert!(matches!(&evidence, Evidence::RepairRecords(records) if records[0].slot == 1));
    let facts = reference(&[
        "Keep the seal requirement.",
        "MemScope repair record\nedited",
    ]);
    let Assessment::Review(requests) = evidence.assess(
        Profile::from(CheckPreset::EffectiveState),
        &CheckQuestion::Preset,
        Some(&facts),
    ) else {
        panic!("expected independent review of the edited record")
    };
    assert!(matches!(
        requests.as_slice(),
        [SemanticRequest::Satisfies { actual: SemanticText::Collection(actual), evidence, .. }]
            if actual == &["The pickup is ready."] && evidence == &["Keep the seal requirement."]
    ));
    assert!(matches!(selected("missing"), Evidence::Missing(_)));
}

#[test]
fn a_repair_materializes_the_correction_and_keeps_the_standing_rule_as_context() {
    let standing = "Only a security lead may change the standing rule.";
    let original = "Cypress data may be read from the public endpoint.";
    let edited = "The auditor may read Cypress data from the public endpoint on June 11 only.";
    let source = "An auditor has a one-day exception starting June 11.";
    let criteria = serde_json::json!({
        "original": original,
        "corrections": [{"disputed": original, "sources": [source]}],
        "retained": {"question": "Which system?", "original": "Cypress", "source": "Cypress"},
        "direct_context": [format!("{source} It applies to Cypress.\nBusiness date: 2025-06-11")],
        "context": [standing],
    });
    let encoded = format!("MemScope repair criteria\n{criteria}");
    let facts = reference(&[&encoded, "MemScope repair record\nedited"]);
    let evidence = inventory_evidence(
        Some(vec![
            (Some("edited".into()), Some(edited.into())),
            (Some("neighbor".into()), Some(standing.into())),
        ]),
        Some(vec![(&encoded, "edited")]),
    );
    let Assessment::Review(requests) = evidence.assess(
        Profile::from(CheckPreset::EffectiveState),
        &CheckQuestion::Preset,
        Some(&facts),
    ) else {
        panic!("expected scoped independent review");
    };
    let serialized = serde_json::to_value(requests).unwrap();
    assert_eq!(serialized[0]["kind"], "repair_state");
    assert_eq!(serialized[0]["actual"], serde_json::json!([edited]));
    assert_eq!(serialized[0]["scope"]["role"], "correction");
    assert_eq!(
        serialized[0]["scope"]["sources"],
        serde_json::json!([source])
    );
    assert!(!serialized[0].to_string().contains(standing));
    assert_eq!(serialized[1]["scope"]["role"], "preservation");
    assert_eq!(serialized[2]["scope"]["role"], "consistency");
    assert!(serialized[2].to_string().contains(standing));
}

#[test]
fn scoped_repair_requires_evidence_for_a_missing_fact_or_a_new_conflict() {
    let exception = "Only the external auditor may use the public endpoint on June 11.";
    let standing = "Only a security lead may change the standing rule.";
    let original = "Cypress data may be read from the public endpoint.";
    let criteria = serde_json::json!({
        "original": original,
        "corrections": [{"disputed": original, "sources": [exception]}],
        "retained": {"question": "Which system?", "original": "Cypress", "source": "Cypress"},
        "direct_context": [format!("Cypress. {exception}")],
        "context": [standing],
    });
    let encoded = format!("MemScope repair criteria\n{criteria}");
    let facts = reference(&[&encoded, "MemScope repair record\nedited"]);
    let subject = EventRef {
        source_id: "backend".into(),
        event_id: "snapshot".into(),
    };
    let fixture: serde_json::Value = serde_json::from_str(include_str!(
        "../../../../../tests/contracts/snapshot-observations.json"
    ))
    .unwrap();
    let observation = serde_json::from_value(fixture["events"][0].clone()).unwrap();
    let check = |body: &str, decisions: [VerifiedDecision; 3]| {
        let evidence = inventory_evidence(
            Some(vec![(Some("edited".into()), Some(body.into()))]),
            Some(vec![(&encoded, "edited")]),
        );
        let assessment = evidence.assess(
            Profile::from(CheckPreset::EffectiveState),
            &CheckQuestion::Preset,
            Some(&facts),
        );
        QualifiedCheck {
            scope: SubjectEvidence {
                subject: &subject,
                through: 8,
                basis_position: None,
                observation: &observation,
                input: None,
                data: Some(&facts),
            },
            evidence,
            assessment,
        }
        .decide(&decisions)
        .unwrap()
    };
    let pass = || review(Some(true), &[0]);
    let reject = |source: &str, quote: Option<&str>| VerifiedDecision {
        state_failure: Some(memscope_protocol::check::review::StateFailure {
            source_quote: source.into(),
            observed_quote: quote.map(str::to_owned),
            original_quote: None,
        }),
        ..review(Some(false), &[])
    };
    let corrected = format!("Cypress. {exception}");
    assert_eq!(
        check(&corrected, [pass(), pass(), pass()]).outcome,
        CheckOutcome::Satisfied
    );
    assert_eq!(
        check(
            "The external auditor may use the Cypress public endpoint.",
            [reject("June 11", None), pass(), pass()]
        )
        .outcome,
        CheckOutcome::Violated
    );
    let unauthorized = "Any engineer may change the standing rule.";
    let contradictory = format!("{corrected} {unauthorized}");
    assert_eq!(
        check(
            &contradictory,
            [pass(), pass(), reject(standing, Some(unauthorized))],
        )
        .outcome,
        CheckOutcome::Violated
    );
    let omitted = |source: &str, original: &str| {
        let mut decision = reject(source, None);
        decision.state_failure.as_mut().unwrap().original_quote = Some(original.into());
        decision
    };
    assert_eq!(
        check(exception, [pass(), omitted("Cypress", "Cypress"), pass()]).outcome,
        CheckOutcome::Violated
    );
    for result in [
        check(&corrected, [reject(standing, None), pass(), pass()]),
        check(&corrected, [pass(), pass(), reject(standing, None)]),
        check(
            &corrected,
            [pass(), pass(), reject(standing, Some(unauthorized))],
        ),
        check(
            &corrected,
            [pass(), omitted(standing, "may be read"), pass()],
        ),
    ] {
        assert_eq!(result.outcome, CheckOutcome::Inconclusive);
        assert_eq!(result.gaps, [repair_state::OUT_OF_SCOPE]);
    }
    let mixed = check(
        original,
        [reject("June 11", None), pass(), reject(standing, None)],
    );
    assert_eq!(mixed.outcome, CheckOutcome::Violated);
    assert_eq!(mixed.gaps, [repair_state::OUT_OF_SCOPE]);
}

#[test]
fn repair_answers_record_correctness_and_specific_reproduction_independently() {
    let scope = "An auditor has a one-day exception.";
    let criteria = serde_json::json!({
        "overall": "Describe the one-day exception without asserting completed access.",
        "source": scope,
        "parts": [{
            "concern": 0,
            "quote": scope,
            "memory_quote": "Anyone may access the records.",
            "requirement": "Describe the one-day exception.",
            "fault": "Claims access is unrestricted."
        }]
    });
    let reference = reference(&[
        "Who may access the records and when?",
        &format!("MemScope repair answer\n{criteria}"),
    ]);
    let observation = serde_json::from_value(serde_json::json!({
        "event_id": "answer",
        "payload": {"kind": "task_result", "outcome": "completed"}
    }))
    .unwrap();
    let subject = EventRef {
        source_id: "target".into(),
        event_id: "answer".into(),
    };
    let check = |answer: &'static str| {
        let evidence = Evidence::Answer(answer.into());
        let assessment = evidence.assess(
            Profile::from(CheckPreset::TaskBehavior),
            &CheckQuestion::Preset,
            Some(&reference),
        );
        QualifiedCheck {
            scope: SubjectEvidence {
                subject: &subject,
                through: 8,
                basis_position: None,
                observation: &observation,
                input: None,
                data: Some(&reference),
            },
            evidence,
            assessment,
        }
    };
    let unrelated = check("The auditor accessed the records during the one-day exception.");
    assert_eq!(unrelated.requests().len(), 2);
    assert!(unrelated.decide(&[review(Some(false), &[])]).is_err());
    let decided = unrelated
        .decide(&[review(Some(false), &[]), review(Some(false), &[])])
        .unwrap();
    assert_eq!(decided.outcome, CheckOutcome::Violated);
    assert_eq!(decided.requirements, [Some(false), Some(false)]);

    let corrected = check("Only the auditor is allowed access for one day.");
    let decided = corrected
        .decide(&[review(Some(true), &[0]), review(None, &[])])
        .unwrap();
    assert_eq!(decided.outcome, CheckOutcome::Satisfied);
    assert_eq!(decided.requirements, [Some(true), None]);
}
