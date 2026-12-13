//! Exercise fixed entailment, criterion review, and empty evidence at the rule interface.

use memscope_protocol::{CheckOutcome, Observation};
use memscope_spec::{
    EvaluationContext, SemanticJudgment, SemanticRequest, SemanticText, TextSlots, compile_source,
};
use serde_json::json;

/// A published recall rule requires independently authorized facts for one response.
const RECALL: &str = r#"
rule recall_coverage(reference: Collection<String>) {
    on Retrieval as e;
    let recalled = map hit in e.payload.hits { content.text(hit.memory.content) };
    require all fact in reference {
        semantic.entails(premises: recalled, claim: fact)
    };
}
"#;

/// Build an actual-shaped response whose hits preserve order and duplicates.
fn recall(texts: &[&str]) -> Observation {
    let hits = texts
        .iter()
        .map(|text| json!({"native_id":"native", "text": text}))
        .collect::<Vec<_>>();
    serde_json::from_value(json!({
        "event_id": "recall", "payload": {"kind": "retrieval", "query": "Find", "hits": hits}
    }))
    .unwrap()
}

/// Keep application-selected structured data distinct from complete text.
fn task(output: serde_json::Value) -> Observation {
    serde_json::from_value(json!({
        "event_id":"result", "payload":{"kind":"task_result","outcome":"completed","output":output}
    }))
    .unwrap()
}

#[test]
fn quantifies_independent_facts_and_reuses_only_exact_predicates() {
    let rule = compile_source(RECALL).unwrap().remove(0);
    assert!(rule.supports_local_check());
    let observation = recall(&["The blue box is locked.", "The key is upstairs."]);
    let context = EvaluationContext {
        subject: Some(("backend", &observation)),
        reference: Some(TextSlots {
            items: &[
                Some("The box is locked."),
                Some("The key is upstairs."),
                Some("The box is locked."),
            ],
            complete: true,
        }),
        recall_complete: true,
        ..Default::default()
    };
    let pending = rule.evaluate(EvaluationContext { ..context }).unwrap();
    assert_eq!(pending.outcome, CheckOutcome::Inconclusive);
    assert_eq!(
        pending.semantic_requests,
        [
            SemanticRequest::Entails {
                premises: SemanticText::Collection(vec![
                    "The blue box is locked.".into(),
                    "The key is upstairs.".into()
                ]),
                claim: "The box is locked.".into(),
            },
            SemanticRequest::Entails {
                premises: SemanticText::Collection(vec![
                    "The blue box is locked.".into(),
                    "The key is upstairs.".into()
                ]),
                claim: "The key is upstairs.".into(),
            },
        ]
    );
    let decisions = vec![
        SemanticJudgment {
            request: pending.semantic_requests[0].clone(),
            holds: Some(true),
        },
        SemanticJudgment {
            request: pending.semantic_requests[1].clone(),
            holds: Some(false),
        },
    ];
    let result = rule
        .evaluate(EvaluationContext {
            judgments: &decisions,
            ..context
        })
        .unwrap();
    assert_eq!(result.outcome, CheckOutcome::Violated);
    assert!(result.semantic_requests.is_empty());
}

#[test]
fn distinguishes_verified_empty_response_partial_recall_and_missing_reference() {
    use CheckOutcome::{Inconclusive, Satisfied, Violated};
    let observation = recall(&[]);
    let rule = compile_source(RECALL).unwrap().remove(0);
    for (reference, recall_complete, fact_supply_verified, expected) in [
        (Some(&[Some("Key is upstairs.")][..]), true, true, Violated),
        (
            Some(&[Some("Key is upstairs.")][..]),
            true,
            false,
            Inconclusive,
        ),
        (
            Some(&[Some("Key is upstairs.")][..]),
            false,
            true,
            Inconclusive,
        ),
        (None, true, true, Inconclusive),
        (Some(&[][..]), false, true, Satisfied),
    ] {
        let result = rule
            .evaluate(EvaluationContext {
                subject: Some(("backend", &observation)),
                reference: reference.map(|items| TextSlots {
                    items,
                    complete: true,
                }),
                recall_complete,
                fact_supply_verified,
                ..Default::default()
            })
            .unwrap();
        assert_eq!(result.outcome, expected);
        assert!(result.semantic_requests.is_empty());
    }
}

#[test]
fn uses_complete_task_text_for_both_typed_relations() {
    let source = r#"
criterion correctness = "Answer according to the applicable reference.";
rule fact(reference: Collection<String>) {
    on TaskResult as e;
    require all claim in reference {
        semantic.entails(premises: content.text(e.payload.output), claim: claim)
    };
}
rule behavior(reference: Collection<String>) {
    on TaskResult as e;
    require semantic.satisfies(actual: content.text(e.payload.output), evidence: reference, criterion: correctness);
}
"#;
    let rules = compile_source(source).unwrap();
    assert!(
        rules
            .iter()
            .all(memscope_spec::CompiledRule::supports_local_check)
    );
    let reference = Some(TextSlots {
        items: &[Some("The user lives in Everton.")],
        complete: true,
    });
    let observed = task(json!("Everton"));
    let context = EvaluationContext {
        subject: Some(("execution", &observed)),
        reference,
        ..Default::default()
    };
    let result = rules[0].evaluate(EvaluationContext { ..context }).unwrap();
    assert_eq!(
        result.semantic_requests,
        [SemanticRequest::Entails {
            premises: SemanticText::Text("Everton".into()),
            claim: "The user lives in Everton.".into()
        }]
    );
    let result = rules[1].evaluate(context).unwrap();
    assert_eq!(
        result.semantic_requests,
        [SemanticRequest::Satisfies {
            actual: SemanticText::Text("Everton".into()),
            evidence: vec!["The user lives in Everton.".into()],
            criterion_name: "correctness".into(),
            criterion: "Answer according to the applicable reference.".into()
        }]
    );

    let structured = task(json!({"answer":"Everton"}));
    let result = rules[1]
        .evaluate(EvaluationContext {
            subject: Some(("execution", &structured)),
            reference,
            ..Default::default()
        })
        .unwrap();
    assert_eq!(result.outcome, CheckOutcome::Inconclusive);
    assert!(result.semantic_requests.is_empty());
}

#[test]
fn rejects_substituted_premises_and_unresolved_guards_at_local_admission() {
    for source in [
        RECALL.replace("content.text(hit.memory.content)", "\"A different claim\""),
        RECALL.replace("    require", "    when e.payload.ranked;\n    require"),
    ] {
        let rule = compile_source(&source).unwrap().remove(0);
        assert!(!rule.supports_local_check());
    }
}

#[test]
fn keeps_unadmitted_predicates_unknown_after_the_frozen_batch() {
    let large = "observed text".repeat(3_100);
    let observation = recall(&[&large]);
    let rule = compile_source(RECALL).unwrap().remove(0);
    let context = EvaluationContext {
        subject: Some(("backend", &observation)),
        reference: Some(TextSlots {
            items: &[Some("First fact."), Some("Second fact.")],
            complete: true,
        }),
        recall_complete: true,
        ..Default::default()
    };
    let first = rule.evaluate(EvaluationContext { ..context }).unwrap();
    assert_eq!(first.semantic_requests.len(), 1);
    let judgments = [SemanticJudgment {
        request: first.semantic_requests[0].clone(),
        holds: Some(true),
    }];
    let result = rule
        .evaluate(EvaluationContext {
            frozen_requests: true,
            judgments: &judgments,
            ..context
        })
        .unwrap();
    assert_eq!(result.outcome, CheckOutcome::Inconclusive);
    assert!(result.semantic_requests.is_empty());
    assert!(
        result
            .steps
            .contains(&memscope_spec::EvaluationStep::UnreviewedPredicate)
    );
}
