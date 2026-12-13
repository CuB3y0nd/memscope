//! Compile and evaluate task termination rules against frozen protocol observations.

use std::fmt::Write;

use memscope_protocol::CheckOutcome;
use memscope_protocol::{CapturedText, Observation, ObservationEvent, TaskOutcome};
use memscope_spec::{EvaluationContext, EvaluationError, compile_source};

/// A source-local identity that the Journal could receive from independent producers.
const EVENT_ID: &str = "13a669e7-69eb-42e3-be78-72696f7cf033";

/// Build a protocol observation stored under the caller's selected source.
fn task_result(outcome: TaskOutcome) -> Observation {
    Observation {
        event_id: EVENT_ID.to_owned(),
        producer_id: None,
        producer_epoch: None,
        sequence: None,
        session_id: Some("example-session".to_owned()),
        run_id: Some("1fe2f4dc-67b2-4f42-8628-acfe865b688e".to_owned()),
        operation_id: None,
        authentication: None,
        request_context: None,
        payload: ObservationEvent::TaskResult {
            outcome,
            output: None,
        },
    }
}

#[test]
fn checks_observed_task_termination_and_keeps_the_source_bound_reference() {
    let rules = compile_source(
        "rule observe_completion {
            on TaskResult as e;
            require e.payload.outcome == TaskOutcome.Completed;
        }",
    )
    .expect("compile a task termination rule");

    let event = task_result(TaskOutcome::Failed);
    let result = rules[0]
        .evaluate(EvaluationContext {
            subject: Some(("example-execution", &event)),
            reference: None,
            ..Default::default()
        })
        .expect("evaluate an observed task result");

    assert_eq!(rules[0].name(), "observe_completion");
    assert_eq!(result.outcome, CheckOutcome::Violated);
    let evidence = result.evidence.expect("observed evidence");
    assert_eq!(evidence.source_id, "example-execution");
    assert_eq!(evidence.event_id, EVENT_ID);
}

#[test]
fn applies_a_guard_and_conjoins_requirements_in_source_order() {
    let rules = compile_source(
        "rule no_unexpected_failure {
            on TaskResult as event;
            when event.payload.outcome != TaskOutcome.Cancelled;
            require !(event.payload.outcome == TaskOutcome.Failed) && true;
            require true == (false || true);
        }",
    )
    .expect("compile the guarded rule");

    for (outcome, expected, evaluated) in [
        (TaskOutcome::Cancelled, CheckOutcome::NotApplicable, 0),
        (TaskOutcome::Failed, CheckOutcome::Violated, 1),
        (TaskOutcome::Completed, CheckOutcome::Satisfied, 2),
    ] {
        let event = task_result(outcome);
        let result = rules[0]
            .evaluate(EvaluationContext {
                subject: Some(("example-execution", &event)),
                reference: None,
                ..Default::default()
            })
            .expect("evaluate the selected event");
        assert_eq!(result.outcome, expected);
        assert_eq!(result.evaluated_requirements, evaluated);
    }
}

#[test]
fn a_missing_task_result_cannot_pass_or_make_the_rule_inapplicable() {
    let rules = compile_source(
        "rule no_cancellation {
            on TaskResult as e;
            when false;
            require true;
        }",
    )
    .expect("compile the rule");

    let result = rules[0]
        .evaluate(EvaluationContext {
            subject: None,
            reference: None,
            ..Default::default()
        })
        .expect("evaluate a missing subject");
    assert_eq!(result.outcome, CheckOutcome::Inconclusive);
    assert!(result.evidence.is_none());
    assert_eq!(result.evaluated_requirements, 0);
}

#[test]
fn refuses_a_nonterminal_observation_as_a_task_result() {
    let rules =
        compile_source("rule rule_name { on TaskResult as e; require true; }").expect("compile");

    let mut event = task_result(TaskOutcome::Completed);
    event.payload = ObservationEvent::TaskStarted {
        input: CapturedText::NotCaptured,
    };
    assert!(matches!(
        rules[0].evaluate(EvaluationContext {
            subject: Some(("example-execution", &event)),
            reference: None,
            ..Default::default()
        }),
        Err(EvaluationError::SubjectMismatch),
    ));
}

#[test]
fn derives_distinct_references_when_two_sources_report_the_same_local_event_id() {
    let rules = compile_source(
        "rule no_failure { on TaskResult as e; require e.payload.outcome != TaskOutcome.Failed; }",
    )
    .expect("compile the observed termination rule");
    for (source, task_outcome, expected) in [
        (
            "example-execution-a",
            TaskOutcome::Completed,
            CheckOutcome::Satisfied,
        ),
        (
            "example-execution-b",
            TaskOutcome::Failed,
            CheckOutcome::Violated,
        ),
    ] {
        let event = task_result(task_outcome);
        let evaluation = rules[0]
            .evaluate(EvaluationContext {
                subject: Some((source, &event)),
                reference: None,
                ..Default::default()
            })
            .expect("evaluate");
        assert_eq!(evaluation.outcome, expected);
        let reference = evaluation.evidence.expect("observed evidence");
        assert_eq!(reference.source_id, source);
        assert_eq!(reference.event_id, EVENT_ID);
    }
}

#[test]
fn keeps_missing_semantic_evidence_distinct_from_static_acceptance() {
    let source = r#"criterion matches = "Match approved evidence";
        rule answer(gold: Collection<String>) {
            on TaskResult as t;
            let cancelled = t.payload.outcome == TaskOutcome.Cancelled;
            when !cancelled;
            let done = t.payload.outcome == TaskOutcome.Completed;
            require done && done;
            require semantic.satisfies(criterion: matches, actual: content.text(t.payload.output), evidence: gold);
        }"#;
    let rules = compile_source(source).expect("valid static declaration");
    let evaluate = |outcome| {
        rules[0].evaluate(EvaluationContext {
            subject: Some(("execution", &task_result(outcome))),
            reference: None,
            ..Default::default()
        })
    };
    assert_eq!(
        evaluate(TaskOutcome::Cancelled).unwrap().outcome,
        CheckOutcome::NotApplicable
    );
    assert_eq!(
        evaluate(TaskOutcome::Failed).unwrap().outcome,
        CheckOutcome::Violated
    );
    assert_eq!(
        evaluate(TaskOutcome::Completed).unwrap().outcome,
        CheckOutcome::Inconclusive
    );
    assert_eq!(
        rules[0]
            .evaluate(EvaluationContext {
                subject: None,
                reference: None,
                ..Default::default()
            })
            .unwrap()
            .outcome,
        CheckOutcome::Inconclusive
    );
}

#[test]
fn keeps_declaration_order_and_rejects_ambiguous_rule_names() {
    let first = "rule first { on TaskResult as result; require true; }";
    let second = "rule second { on TaskResult as result; require true; }";
    let rules = compile_source(&format!("{first}\n{second}")).expect("compile distinct rules");
    assert_eq!(
        rules.iter().map(|rule| rule.name()).collect::<Vec<_>>(),
        ["first", "second"]
    );
    let duplicate = compile_source(&format!("{first}\n{first}")).expect_err("duplicate names");
    assert!(duplicate.to_string().contains("duplicate declaration"));
}

#[test]
fn rules_and_variables_cannot_shadow_namespaces_or_fixed_types() {
    for name in [
        "Criterion",
        "facts",
        "content",
        "obs",
        "semantic",
        "Collection",
        "TaskOutcome",
        "ContextFragmentRef",
        "ObservationEvent",
        "OperationInputRef",
        "CheckResult",
        "CheckOutcome",
    ] {
        for source in [
            format!("rule {name} {{ on TaskResult as e; require true; }}"),
            format!("rule check {{ on TaskResult as {name}; require true; }}"),
            format!("rule check {{ on TaskResult as e; let {name} = true; require true; }}"),
        ] {
            let error = compile_source(&source).expect_err(&source);
            assert_eq!(error.code, "MSPEC_NAME", "{source}");
            assert_eq!(&source[error.span], name);
        }
    }
}

#[test]
fn memory_is_a_valid_local_binding() {
    compile_source(
        r#"rule has_text {
            on RecallState as e;
            let memory = e.payload.memory;
            require content.text(memory.content) != "";
        }"#,
    )
    .expect("memory can name a local observation");
}

#[test]
fn counts_expression_depth_across_shallow_let_bindings() {
    let mut source = String::from("rule depth { on TaskResult as e; let v0 = false;\n");
    for i in 1..=127 {
        writeln!(source, "let v{i} = !v{};", i - 1).unwrap();
    }
    let rules = compile_source(&format!("{source}require v127; }}")).expect("depth 127");
    let event = task_result(TaskOutcome::Completed);
    let result = rules[0]
        .evaluate(EvaluationContext {
            subject: Some(("execution", &event)),
            reference: None,
            ..Default::default()
        })
        .unwrap();
    assert_eq!(result.outcome, CheckOutcome::Satisfied);

    source.push_str("let v128 = !v127; require v128; }");
    let error = compile_source(&source).expect_err("depth 128 exceeds the limit");
    assert_eq!(error.code, "MSPEC_LIMIT");
    assert_eq!(error.span.start, source.rfind('!').unwrap());
}

#[test]
fn bounds_flat_expression_depth_before_recursive_evaluation() {
    let source = format!(
        "rule depth {{ on TaskResult as e; require {}true; }}",
        "true && ".repeat(2_000),
    );
    let formatted = memscope_spec::format_source(&source).expect("format a valid expression");
    let failure = compile_source(&formatted).expect_err("reject unsafe expression depth");
    assert!(failure.to_string().contains("depth limit"));
}

#[test]
fn keeps_unknown_distinct_from_false_and_short_circuits_on_decisive_evidence() {
    use CheckOutcome::{Inconclusive, Satisfied, Violated};
    let mut event = task_result(TaskOutcome::Completed);
    for (expression, expected) in [
        ("t.sequence > 2 || true", Satisfied),
        ("t.sequence > 2 && false", Violated),
        ("t.sequence == t.sequence", Inconclusive),
        ("t.sequence > 2 || !(t.sequence > 2)", Inconclusive),
        ("t.sequence < 4; require false", Violated),
        ("1 < 2 && 2 >= 2 && 3 > 1 && 3 <= 3", Satisfied),
        ("2 > 2", Violated),
        ("ActorRole.Initiator == ActorRole.Executor", Violated),
        (
            r#"content.text(t.payload.output) == "answer""#,
            Inconclusive,
        ),
        (r#""a" == "\u0061""#, Satisfied),
    ] {
        let source = format!("rule example {{ on TaskResult as t; require {expression}; }}");
        let rule = compile_source(&source).unwrap().remove(0);
        let result = rule
            .evaluate(EvaluationContext {
                subject: Some(("execution", &event)),
                reference: None,
                ..Default::default()
            })
            .unwrap();
        assert_eq!(result.outcome, expected, "{expression}");
    }
    let rule =
        compile_source("rule example { on TaskResult as t; when t.sequence > 2; require false; }")
            .unwrap()
            .remove(0);
    let result = rule
        .evaluate(EvaluationContext {
            subject: Some(("execution", &event)),
            reference: None,
            ..Default::default()
        })
        .unwrap();
    assert_eq!(result.outcome, Inconclusive);
    assert_eq!(result.evaluated_requirements, 0);
    event.sequence = Some("3".to_owned().try_into().unwrap());
    assert_eq!(
        rule.evaluate(EvaluationContext {
            subject: Some(("execution", &event)),
            reference: None,
            ..Default::default()
        })
        .unwrap()
        .outcome,
        Violated
    );
}

#[test]
fn quantifiers_preserve_unknown_slots_and_stop_at_a_decisive_witness() {
    use CheckOutcome::{Inconclusive, Satisfied, Violated};
    use memscope_spec::TextSlots;

    let event = task_result(TaskOutcome::Completed);
    for (operator, items, complete, expected) in [
        ("all", vec![], true, Satisfied),
        ("exists", vec![], true, Violated),
        ("all", vec![], false, Inconclusive),
        ("exists", vec![None, Some("yes")], false, Satisfied),
        ("all", vec![Some("yes"), None, Some("no")], false, Violated),
        ("all", vec![None, Some("yes")], true, Inconclusive),
        ("exists", vec![Some("no"), None], true, Inconclusive),
        ("exists", vec![Some("no")], false, Inconclusive),
        ("all", vec![Some("yes"), Some("yes")], true, Satisfied),
    ] {
        let source = format!(
            r#"rule check(items: Collection<String>) {{
            on TaskResult as t;
            let truths = map item in items {{ item == "yes" }};
            require {operator} decision in truths {{ decision }};
        }}"#
        );
        let rule = compile_source(&source).unwrap().remove(0);
        let input = TextSlots {
            items: &items,
            complete,
        };
        let result = rule
            .evaluate(EvaluationContext {
                subject: Some(("execution", &event)),
                reference: Some(input),
                ..Default::default()
            })
            .unwrap();
        assert_eq!(result.outcome, expected, "{operator} {items:?}");
    }
}

#[test]
fn keeps_witness_positions_and_skipped_operands_without_guessing_missing_inputs() {
    use memscope_spec::{EvaluationStep, TextSlots};
    let event = task_result(TaskOutcome::Completed);
    let subject = Some(("execution", &event));
    let rule = compile_source(
        r#"rule verified(items: Collection<String>) {
        on TaskResult as t;
        require exists s in items { s == "known" } || true;
    }"#,
    )
    .unwrap()
    .remove(0);
    let missing = rule
        .evaluate(EvaluationContext {
            subject,
            reference: None,
            ..Default::default()
        })
        .unwrap();
    assert_eq!(missing.outcome, CheckOutcome::Satisfied);
    assert!(missing.steps.is_empty());
    let input = TextSlots {
        items: &[None, Some("known"), Some("known")],
        complete: false,
    };
    let result = rule
        .evaluate(EvaluationContext {
            subject,
            reference: Some(input),
            ..Default::default()
        })
        .unwrap();
    assert!(matches!(
        result.steps.as_slice(),
        [
            EvaluationStep::Witness {
                position: 1,
                value: true,
                skipped: 1,
                ..
            },
            EvaluationStep::SkippedOperand(_)
        ]
    ));
}

#[test]
fn shares_one_budget_across_clauses_and_never_reports_exhaustion_as_false() {
    use memscope_spec::{EvaluationStep, TextSlots};
    let event = task_result(TaskOutcome::Completed);
    let rule = compile_source(
        "rule bounded(items: Collection<String>) {
        on TaskResult as t; require all s in items { true }; require true;
    }",
    )
    .unwrap()
    .remove(0);
    // The quantifier and final requirement cost one step each. Every slot
    // costs a scan and a predicate, reaching the 10,000 step budget at 4,999.
    let items = vec![Some("value"); 5_000];
    for (length, expected) in [
        (4_999, CheckOutcome::Satisfied),
        (5_000, CheckOutcome::Inconclusive),
    ] {
        let result = rule
            .evaluate(EvaluationContext {
                subject: Some(("execution", &event)),
                reference: Some(TextSlots {
                    items: &items[..length],
                    complete: true,
                }),
                ..Default::default()
            })
            .unwrap();
        assert_eq!(result.outcome, expected);
        assert_eq!(
            result.steps.contains(&EvaluationStep::BudgetExhausted),
            length == 5_000
        );
    }
}
