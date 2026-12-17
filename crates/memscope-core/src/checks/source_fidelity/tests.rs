//! Cover the fixed predicate and preserve the exact review positions.

use super::*;

#[test]
fn reviews_one_claim_with_the_original_order_and_duplicates() {
    let observed: Observation = serde_json::from_value(serde_json::json!({
        "event_id": "write",
        "payload": {"kind": "mutation", "native_id": "native", "change": "write"}
    }))
    .unwrap();
    let inputs = DirectInputs {
        claim: "The user booked a train ticket.".into(),
        slots: vec![
            "I am considering taking the train.".into(),
            "I am considering taking the train.".into(),
            "I have not booked anything.".into(),
        ],
    };
    let pending = evaluate(&CheckQuestion::Preset, &observed, Some(&inputs), &[]);
    let request = SemanticRequest::Entails {
        premises: SemanticText::Collection(inputs.slots.clone()),
        claim: inputs.claim.clone(),
    };
    assert_eq!(pending.semantic_requests, std::slice::from_ref(&request));
    for (holds, outcome) in [
        (Some(false), CheckOutcome::Violated),
        (Some(true), CheckOutcome::Satisfied),
        (None, CheckOutcome::Inconclusive),
    ] {
        let review = [SemanticJudgment {
            request: request.clone(),
            holds,
        }];
        let decided = evaluate(&CheckQuestion::Preset, &observed, Some(&inputs), &review);
        assert_eq!(decided.outcome, outcome);
        assert!(decided.semantic_requests.is_empty());
        let erased = evaluate(&CheckQuestion::Preset, &observed, None, &review);
        assert_eq!(erased.outcome, CheckOutcome::Inconclusive);
        assert!(erased.semantic_requests.is_empty());
    }
}
