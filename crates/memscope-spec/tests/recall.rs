//! Verify offline interpretation of a semantic recall obligation.

use memscope_protocol::{CheckOutcome, Observation};
use memscope_spec::{SatisfactionJudgment, TextSlots, compile_source};
use serde_json::json;

/// The same generic obligation used to evaluate a real replay.
const SOURCE: &str = include_str!("../../../benchmarks/rules/recall-sufficiency.mspec");

/// A frozen recall with two slots, including a recall of an identical record.
fn retrieval() -> Observation {
    serde_json::from_value(json!({
        "event_id": "84531e95-5b32-4a00-8bdb-d35e96f11153",
        "payload": {
            "kind": "retrieval",
            "query": "Which department does the user supervise?",
            "hits": [
                {"native_id": "a", "text": "The user directs Finance.", "mutation_event_id": null},
                {"native_id": "a", "text": "The user directs Finance.", "mutation_event_id": null},
            ]
        }
    }))
    .expect("valid observation")
}

/// The fixture author independently confirms equivalence of the two phrasings.
const APPROVED: TextSlots<'_> = TextSlots {
    items: &[Some("The user leads the Finance department.")],
    complete: true,
};

#[test]
fn a_frozen_judgment_decides_only_its_exact_criterion_and_evidence() {
    let rules = compile_source(SOURCE).expect("compile");
    let subject = retrieval();
    let observed = Some(("backend", &subject));
    let pending = rules[0]
        .evaluate_retrieval(observed, true, Some(APPROVED), &[])
        .expect("resolve");
    assert_eq!(pending.outcome, CheckOutcome::Inconclusive);
    let [mut request] = pending.semantic_requests.try_into().expect("one judgment");
    assert_eq!(request.actual, ["The user directs Finance."; 2]);

    request.evidence[0] = "The user leads Engineering.".to_owned();
    let mut decision = SatisfactionJudgment {
        request,
        holds: Some(false),
    };
    let mismatch = rules[0]
        .evaluate_retrieval(
            observed,
            true,
            Some(APPROVED),
            std::slice::from_ref(&decision),
        )
        .expect("ignore unrelated ruling");
    assert_eq!(mismatch.outcome, CheckOutcome::Inconclusive);

    let [request] = mismatch
        .semantic_requests
        .try_into()
        .expect("correct request");
    decision.request = request;
    for (holds, expected) in [
        (Some(true), CheckOutcome::Satisfied),
        (Some(false), CheckOutcome::Violated),
        (None, CheckOutcome::Inconclusive),
    ] {
        decision.holds = holds;
        let result = rules[0]
            .evaluate_retrieval(
                observed,
                true,
                Some(APPROVED),
                std::slice::from_ref(&decision),
            )
            .expect("consume supplied independent ruling");
        assert_eq!(result.outcome, expected);
        assert!(result.semantic_requests.is_empty());
    }
}

#[test]
fn incomplete_actual_or_independent_text_never_reaches_a_semantic_method() {
    let rules = compile_source(SOURCE).expect("compile");
    let subject = retrieval();
    let observed = Some(("backend", &subject));
    for (complete, input) in [
        (false, Some(APPROVED)),
        (true, None),
        (
            true,
            Some(TextSlots {
                items: &[None],
                complete: true,
            }),
        ),
        (
            true,
            Some(TextSlots {
                complete: false,
                ..APPROVED
            }),
        ),
    ] {
        let result = rules[0]
            .evaluate_retrieval(observed, complete, input, &[])
            .expect("coverage");
        assert_eq!(result.outcome, CheckOutcome::Inconclusive);
        assert!(result.semantic_requests.is_empty());
    }
}

#[test]
fn a_decisive_clause_drops_a_semantic_request_that_cannot_change_the_outcome() {
    let source = SOURCE.replace("    );", "    ) && false;");
    let rules = compile_source(&source).expect("compile");
    let subject = retrieval();
    let result = rules[0]
        .evaluate_retrieval(Some(("backend", &subject)), true, Some(APPROVED), &[])
        .expect("evaluate");
    assert_eq!(result.outcome, CheckOutcome::Violated);
    assert!(result.semantic_requests.is_empty());
}

#[test]
fn a_literal_projection_cannot_be_substituted_with_native_recall_text() {
    let source = SOURCE.replace(
        "content.text(hit.memory.content)",
        "\"This is a literal, not observed evidence.\"",
    );
    let rules = compile_source(&source).expect("valid but unsupported projection");
    assert!(!rules[0].supports_recall_satisfaction());
    let subject = retrieval();
    let result =
        rules[0].evaluate_retrieval(Some(("backend", &subject)), true, Some(APPROVED), &[]);
    assert!(matches!(
        result,
        Err(memscope_spec::EvaluationError::CapabilityGap)
    ));
}

#[test]
fn local_recall_admission_checks_the_guard_and_clauses() {
    for clause in [
        "when true;",
        "when e.payload.ranked;",
        "when content.text(e.payload.query) == \"Control\";",
    ] {
        let source = SOURCE.replace("    require", &format!("    {clause}\n    require"));
        let rules = compile_source(&source).expect("compile valid guard");
        assert_eq!(
            rules[0].supports_recall_satisfaction(),
            clause == "when true;"
        );
    }
}

#[test]
fn a_short_circuit_keeps_only_requests_still_needed_by_the_rule() {
    let rules = compile_source(
        "criterion unused = \"A skipped criterion\";
         criterion needed = \"An applicable criterion\";
         rule review(required: Collection<String>) {
             on Retrieval as e;
             let replies = map hit in e.payload.hits { content.text(hit.memory.content) };
             let candidate = semantic.satisfies(actual: replies, evidence: required, criterion: needed);
             when candidate || true;
             require semantic.satisfies(actual: replies, evidence: required, criterion: unused) || true;
             require candidate;
         }",
    )
    .expect("compile the guarded rule");
    assert!(!rules[0].supports_recall_satisfaction());
    let subject = retrieval();
    let result = rules[0]
        .evaluate_retrieval(Some(("backend", &subject)), true, Some(APPROVED), &[])
        .expect("resolve the required predicate");
    assert_eq!(result.outcome, CheckOutcome::Inconclusive);
    let [request] = result
        .semantic_requests
        .try_into()
        .expect("only the required predicate");
    assert_eq!(request.criterion_name, "needed");
}
