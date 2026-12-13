//! Static source checks are independent of evidence availability and backend selection.

use memscope_spec::{compile_source, format_source};

#[test]
fn narrows_real_event_queries_and_collects_every_call_including_lazy_ones() {
    let source = r#"
        rule authorized {
            on TaskResult as task;
            let recalls = obs.events(kind: EventKind.Retrieval, run: task.run_id);
            require all r in recalls {
                all hit in r.payload.hits {
                    facts.read_allowed(memory: hit.memory.key, time: r.occurred_at,
                        principal: r.request_context.principal)
                }
            };
        }
        criterion retained = "Check the complete scope";
        rule preserved(required: Collection<String>) {
            on StateObserved as e;
            let texts = map m in obs.memories(e.payload.snapshot) { content.text(m.content) };
            require semantic.satisfies(evidence: required, criterion: retained, actual: texts);
        }
        rule fidelity {
            on Mutation as e;
            require all change in e.payload.changes {
                all memory in change.after {
                    semantic.entails(premises: obs.inputs(memory), claim: content.text(memory.content))
                }
            };
        }"#;
    let rules = compile_source(source).unwrap();
    assert_eq!(rules.len(), 3);
    assert_eq!(rules[0].environment().language, "0.5");
    assert_eq!(
        rules[0].environment().observation_types,
        memscope_protocol::OBSERVATION_TYPES_VERSION
    );
    assert_eq!(rules[0].environment().primitives, 2);
    assert_eq!(rules[0].subject(), "TaskResult");
    assert_eq!(
        rules[0].primitives().collect::<Vec<_>>(),
        ["facts.read_allowed", "obs.events"]
    );
    assert_eq!(rules[1].parameter(), Some("required"));
    assert_eq!(
        rules[1].primitives().collect::<Vec<_>>(),
        ["content.text", "obs.memories", "semantic.satisfies"]
    );
    assert_eq!(
        rules[2].primitives().collect::<Vec<_>>(),
        ["content.text", "obs.inputs", "semantic.entails"]
    );
    let formatted = format_source(source).unwrap();
    let rechecked = compile_source(&formatted).unwrap();
    assert_ne!(rules[0].source_digest(), rechecked[0].source_digest());
    for (before, after) in rules.iter().zip(rechecked) {
        assert_eq!(before.source_digest(), rules[0].source_digest());
        assert!(before.fields().eq(after.fields()));
        assert!(before.primitives().eq(after.primitives()));
    }
}

#[test]
fn rejects_wrong_subject_signature_argument_type_and_scope() {
    for (clause, code) in [
        ("require e.payload.output;", "MSPEC_FIELD"),
        (
            "require content.text(value: e.payload.query) == \"ok\";",
            "MSPEC_ARGUMENTS",
        ),
        (
            "require all h in e.payload.hits { facts.read_allowed(principal: e.request_context.principal, memory: h.memory.key) };",
            "MSPEC_ARGUMENTS",
        ),
        (
            "require facts.read_allowed(memory: e, memory: e, time: e.occurred_at);",
            "MSPEC_ARGUMENTS",
        ),
        (
            "require all h in e.payload.hits { h.memory.key == \"a\" };",
            "MSPEC_TYPE",
        ),
        ("require obs.data_uses(e);", "MSPEC_CALL"),
        ("require content.decode(e.payload.query);", "MSPEC_CALL"),
        ("require facts.at(e);", "MSPEC_CALL"),
        (
            "require obs.events(kind: \"Retrieval\", run: e.run_id);",
            "MSPEC_TYPE",
        ),
        (
            "require all r in obs.events(kind: EventKind.TaskStarted, run: e.run_id) { r.payload.ranked };",
            "MSPEC_FIELD",
        ),
        (
            "require all hit in e.payload.hits { true }; require hit == e;",
            "MSPEC_NAME",
        ),
        ("require all e in e.payload.hits { true };", "MSPEC_NAME"),
        (
            "when allowed; let allowed = true; require true;",
            "MSPEC_NAME",
        ),
        ("require true || missing;", "MSPEC_NAME"),
        ("require e.payload.hits == e.payload.hits;", "MSPEC_TYPE"),
        ("require e.payload.filter == e.payload.query;", "MSPEC_TYPE"),
        ("require null;", "MSPEC_NAME"),
        ("require \"yes\";", "MSPEC_TYPE"),
        (
            "require TaskOutcome.Missing == TaskOutcome.Completed;",
            "MSPEC_ENUM",
        ),
    ] {
        let source = format!("rule access {{ on Retrieval as e; {clause} }}");
        assert_eq!(
            compile_source(&source).expect_err(clause).code,
            code,
            "{clause}"
        );
    }
}

#[test]
fn checks_integer_width_in_context_and_disallows_implicit_conversions() {
    for (expression, valid) in [
        ("e.sequence <= 18446744073709551615", true),
        ("18446744073709551615 >= e.sequence", true),
        ("e.sequence == 18446744073709551616", false),
        ("9223372036854775808 == 9223372036854775808", false),
        ("9223372036854775807 == 1", true),
        ("e.occurred_at <= e.observed_at", true),
        ("e.occurred_at <= 42", false),
        (
            "e.request_context.business_time.date > \"2025-01-01\"",
            false,
        ),
    ] {
        let source = format!("rule limit {{ on Operation as e; require {expression}; }}");
        assert_eq!(compile_source(&source).is_ok(), valid, "{expression}");
    }
}

#[test]
fn enforces_declaration_order_parameter_scope_and_file_isolation() {
    let criterion = "criterion accurate = \"Verified answer\";";
    let rule = "rule review(input: Collection<String>) { on TaskResult as t;
        require semantic.satisfies(actual: content.text(t.payload.output), evidence: input, criterion: accurate); }";
    compile_source(&format!("{criterion}{rule}")).expect("criterion in scope");
    for source in [
        rule.to_owned(),
        format!("{rule}{criterion}"),
        format!("{criterion}{criterion}"),
        format!("{criterion}{}", rule.replace("review", "accurate")),
        format!("{criterion}{}", rule.replace("as t;", "as input;")),
        format!("{criterion}{}", rule.replace("accurate", "input")),
        rule.replace("TaskResult", "ExperimentResult"),
        "rule x { on TaskStarted as e; require false && e.payload.answer; }".to_owned(),
    ] {
        compile_source(&source).expect_err(&source);
    }
}

#[test]
fn points_to_the_original_utf8_token_after_non_bmp_and_crlf_text() {
    let source = "criterion c = \"检查🙂\";\r\nrule x { on TaskResult as e; require \"💡\" == e.payload.bad; }";
    let error = compile_source(source).unwrap_err();
    assert_eq!(error.code, "MSPEC_FIELD");
    assert_eq!(&source[error.span.clone()], "bad");
    assert_eq!(error.line, 2);
    assert_eq!(
        error.column,
        source
            .lines()
            .nth(1)
            .unwrap()
            .split("bad")
            .next()
            .unwrap()
            .chars()
            .count()
            + 1
    );
}

#[test]
fn follows_static_dependencies_through_event_queries_aliases_and_projections() {
    let source = r#"rule trace {
        on TaskResult as task;
        let recalls = obs.events(run: task.run_id, kind: EventKind.Retrieval);
        let batches = map r in recalls { r.payload.hits };
        require all hits in batches { all item in hits { item.memory.key == item.memory.key } };
        require all r in obs.events(run: task.run_id, kind: EventKind.ContextUse) {
            r.payload.mapping_coverage == CoverageStatus.Complete
        };
    }"#;
    let rules = compile_source(source).unwrap();
    assert!(
        rules[0]
            .fields()
            .any(|path| path == "Retrieval.payload.hits[].memory.key")
    );
    assert!(
        rules[0]
            .fields()
            .any(|path| path == "ContextUse.payload.mapping_coverage")
    );
    assert_eq!(
        rules[0].event_queries().collect::<Vec<_>>(),
        [
            ("TaskResult.run_id", "ContextUse"),
            ("TaskResult.run_id", "Retrieval")
        ]
    );
}

#[test]
fn direct_inputs_require_a_mutation_after_slot_even_through_aliases() {
    for (kind, slots) in [
        ("Mutation", "e.payload.changes"),
        ("Retrieval", "e.payload.hits"),
    ] {
        let body = if kind == "Mutation" {
            "all m in c.before { exists s in obs.inputs(m) { true } }"
        } else {
            "exists s in obs.inputs(c.memory) { true }"
        };
        let source = format!(
            "rule provenance {{ on {kind} as e; let slots = {slots};
            require all c in slots {{ {body} }}; }}"
        );
        assert_eq!(compile_source(&source).unwrap_err().code, "MSPEC_TYPE");
        if kind == "Mutation" {
            compile_source(&source.replace("c.before", "c.after")).unwrap();
        }
    }
}
