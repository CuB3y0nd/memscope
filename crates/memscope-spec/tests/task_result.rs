//! Compile and evaluate task termination rules against frozen protocol observations.

use memscope_protocol::{CapturedText, Observation, ObservationEvent, TaskOutcome};
use memscope_spec::{CheckOutcome, EvaluationError, compile_source};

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
        .evaluate(Some(("example-execution", &event)))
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
            .evaluate(Some(("example-execution", &event)))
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

    let result = rules[0].evaluate(None).expect("evaluate a missing subject");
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
        rules[0].evaluate(Some(("example-execution", &event))),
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
        let evaluation = rules[0].evaluate(Some((source, &event))).expect("evaluate");
        assert_eq!(evaluation.outcome, expected);
        let reference = evaluation.evidence.expect("observed evidence");
        assert_eq!(reference.source_id, source);
        assert_eq!(reference.event_id, EVENT_ID);
    }
}

#[test]
fn rejects_invalid_types_names_and_unimplemented_syntax_with_positions() {
    for (line, rule, expected) in [
        ("on Retrieval as e;", "require true;", "only the TaskResult"),
        (
            "on TaskResult as e;",
            "require e.payload.output;",
            "field is unavailable",
        ),
        (
            "on TaskResult as e;",
            "require missing.payload.outcome == TaskOutcome.Completed;",
            "declared subject",
        ),
        (
            "on TaskResult as e;",
            "require true == TaskOutcome.Failed;",
            "same type",
        ),
        (
            "on TaskResult as e;",
            "require TaskOutcome.Failed;",
            "Boolean expression",
        ),
        (
            "on TaskResult as e;",
            "require TaskOutcome.Complete == e.payload.outcome;",
            "unknown TaskOutcome",
        ),
        (
            "on TaskResult as e;",
            "require count(items: e.payload.hits) == 1;",
            "not executable",
        ),
        (
            "on TaskResult as e;",
            "let x = true; require x;",
            "local bindings",
        ),
    ] {
        let source = format!("rule scope {{\n    {line}\n    {rule}\n}}");
        let error = compile_source(&source).expect_err(rule).to_string();
        let expected_line = if line.contains("Retrieval") {
            "2:"
        } else {
            "3:"
        };
        assert!(error.starts_with(expected_line), "{error}");
        assert!(error.contains(expected), "{error}");
    }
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
    assert!(duplicate.to_string().contains("duplicate rule name"));
}

#[test]
fn rules_and_variables_cannot_shadow_namespaces_or_enums() {
    for name in [
        "schemas",
        "facts",
        "content",
        "obs",
        "semantic",
        "memory",
        "TaskOutcome",
    ] {
        for (rule, alias) in [(name, "event"), ("rule_name", name)] {
            let source = format!("rule {rule} {{ on TaskResult as {alias}; require true; }}");
            let error = compile_source(&source).expect_err("reserved name");
            assert!(error.to_string().contains("shadows"), "{error}");
        }
    }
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
