//! Source grammar and formatter conformance through the public entry point.

use memscope_spec::{MAX_SOURCE_BYTES, compile_source, format_source};

#[test]
fn formats_the_authorization_rule_with_a_trailing_comma() {
    let source = "rule recall_authorization{on Retrieval as e;
        require all hit in e.payload.hits {
            facts.read_allowed(principal:e.request_context.principal,
                               memory:hit.memory.key,time:e.occurred_at)
        };}";
    let formatted = format_source(source).expect("format authorization rule");
    assert_eq!(
        formatted,
        "rule recall_authorization {
    on Retrieval as e;

    require all hit in e.payload.hits {
        facts.read_allowed(
            principal: e.request_context.principal,
            memory: hit.memory.key,
            time: e.occurred_at,
        )
    };
}
",
    );
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
}

#[test]
fn preserves_local_criteria_rule_order_and_input_bindings() {
    let source = r#"// independent expectation
criterion preserve="quoted: \"yes\" or \u5426"; // retained
rule required_memory(required:Collection < String >){on StateObserved as e;
let texts=map memory in obs.memories(e.payload.snapshot){content.text(memory.content)};
require semantic.satisfies(actual:texts,evidence:required,criterion:preserve,);}
rule finished{on TaskResult as e;
let actual=e.payload.outcome;
let skipped=TaskOutcome.Cancelled;
when actual!=skipped;
let expected=TaskOutcome.Completed;
require actual==expected;require !false;}
"#;
    let formatted = format_source(source).expect("format multiple declarations");
    assert_eq!(
        formatted,
        r#"// independent expectation
criterion preserve = "quoted: \"yes\" or \u5426"; // retained

rule required_memory(required: Collection<String>) {
    on StateObserved as e;

    let texts = map memory in obs.memories(e.payload.snapshot) {
        content.text(memory.content)
    };

    require semantic.satisfies(
        actual: texts,
        evidence: required,
        criterion: preserve,
    );
}

rule finished {
    on TaskResult as e;

    let actual = e.payload.outcome;
    let skipped = TaskOutcome.Cancelled;

    when actual != skipped;

    let expected = TaskOutcome.Completed;

    require actual == expected;
    require !false;
}
"#,
    );
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
    for text in [source, &formatted] {
        let rules = compile_source(text).expect("compile both spellings");
        assert_eq!(rules.len(), 2);
        assert_eq!(rules[0].name(), "required_memory");
        assert_eq!(rules[0].parameter(), Some("required"));
        assert_eq!(rules[1].name(), "finished");
        assert_eq!(rules[1].parameter(), None);
    }
}

#[test]
fn allows_keyword_fields_and_labels_and_uses_the_longest_comparison_tokens() {
    let source = r#"rule q { on Retrieval as e;
        require exists n in e.payload.hits {
            !semantic.satisfies(criterion: label, actual: content.text(n.memory.content,), evidence: e.rule)
        };
        require e.true<=10&&e.when>=0||e.as!=e.let;
    }"#;
    let formatted = format_source(source).expect("complete structural grammar");
    assert!(formatted.contains("criterion: label,"));
    assert!(formatted.contains("e.true <= 10 && e.when >= 0 || e.as != e.let"));
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
}

#[test]
fn rejects_invalid_expressions_and_points_to_the_failure() {
    for expression in [
        "a < b < c",
        "a == b != c",
        "content.text()",
        "content.text(a, b)",
        "content.text(a, name: b)",
        "obs.events(run: e.run_id, b)",
        "plain(a)",
        "a.b.c(value)",
        "(a.b)(value)",
        "a[dynamic]",
        "a[\"name\"]",
        "a.rule(value)",
        "{key: value}",
        "1.1",
        "1e3",
        "1 + 2",
        "a - b",
        "-1",
        "\"\\q\"",
        "e;",
        "a = b",
    ] {
        let source = format!("rule demo {{\n on Retrieval as e;\n require {expression};\n}}");
        let error = format_source(&source).expect_err(expression);
        assert_eq!(error.line, 3, "{expression}");
        assert!(error.column >= 10, "{expression}");
    }
}

#[test]
fn rejects_imports_bad_statement_order_and_noncanonical_rule_parameters() {
    for source in [
        "import defaults;",
        "rule empty { on Retrieval as e; }",
        "rule order { on Retrieval as e; require true; when true; }",
        "rule let { on TaskResult as e; require true; }",
        "rule case { on TaskResult as e; require true; let after = true; }",
        "rule r() { on TaskResult as e; require true; }",
        "rule r(x: String) { on TaskResult as e; require true; }",
        "rule r(x: Collection<Bool>) { on TaskResult as e; require true; }",
        "rule r(x: Collection<String>,) { on TaskResult as e; require true; }",
        "rule r(x: Collection<String>, y: Collection<String>) { on TaskResult as e; require true; }",
        "rule r(when: Collection<String>) { on TaskResult as e; require true; }",
    ] {
        assert!(format_source(source).is_err(), "{source}");
    }
}

#[test]
fn bounds_input_and_wraps_large_expressions() {
    assert_eq!(
        format_source(&" ".repeat(MAX_SOURCE_BYTES)).expect("at limit"),
        ""
    );
    let oversized = format!("{}😀", " ".repeat(MAX_SOURCE_BYTES - 1));
    let error = format_source(&oversized).expect_err("input limit");
    assert_eq!(error.code, "MSPEC_LIMIT");
    assert_eq!(&oversized[error.span], "😀");

    let terms = ["some_long_named_expression"; 10].join(" && ");
    let source = format!("rule example {{ on Retrieval as e; require {terms}; }}");
    let formatted = format_source(&source).expect("format long expression");
    assert!(formatted.contains("\n        && "));
    assert!(formatted.lines().all(|line| line.len() <= 80));
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
}

#[test]
fn bounds_nesting_for_each_recursive_expression_form() {
    for (open, close, first_excess_token) in [
        ("(", ")", "true"),
        ("content.text(", ")", "true"),
        ("obs.events(run: ", ")", "true"),
        ("all hit in hits { ", " }", "hits"),
        ("map item in ", " { item }", "true"),
    ] {
        let nested = |depth| {
            format!(
                "rule depth {{ on Retrieval as e; require {}true{}; }}",
                open.repeat(depth),
                close.repeat(depth),
            )
        };
        format_source(&nested(127)).expect("last permitted nesting level");
        let excessive = nested(128);
        let error = format_source(&excessive).expect_err("first excessive nesting level");
        assert_eq!(error.code, "MSPEC_LIMIT", "{open}");
        assert_eq!(&excessive[error.span], first_excess_token);
    }
}

#[test]
fn formatted_files_fit_the_same_byte_limit_on_a_second_pass() {
    let source = format!("//{}", "a".repeat(MAX_SOURCE_BYTES - 3));
    let formatted = format_source(&source).expect("exactly enough room for the newline");
    assert_eq!(formatted.len(), MAX_SOURCE_BYTES);
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
    let error = format_source(&format!("{source}a")).expect_err("no room for the newline");
    assert_eq!(error.code, "MSPEC_LIMIT");
}

#[test]
fn line_endings_do_not_affect_wrapping_at_the_comment_width_boundary() {
    for width in [52, 53, 54] {
        let source = format!(
            "rule test {{ on TaskResult as e; require true && true//{}\r\n; }}",
            "x".repeat(width)
        );
        let formatted = format_source(&source).expect("format CRLF");
        let lf = format_source(&source.replace("\r\n", "\n")).expect("format LF");
        assert_eq!(formatted, lf);
        assert_eq!(format_source(&formatted).expect("format twice"), formatted);
    }
}

#[test]
fn preserves_trivia_across_crlf_and_between_call_tokens() {
    let source = "rule a {\r\n on Retrieval as e; // scope\r\n require content. // call\r\n text(e.payload // field\r\n .output) == \"yes\";\r\n // end of rule\r\n}\r\n";
    let formatted = format_source(source).expect("format comments");
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
    for comment in ["// scope", "// call", "// field", "// end of rule"] {
        assert_eq!(formatted.matches(comment).count(), 1);
    }
    assert!(formatted.contains(".output,\n    )"));
    assert!(!formatted.contains('\r'));
}

#[test]
fn locates_errors_on_original_utf8_boundaries_including_non_bmp_text_and_eof() {
    let source = "criterion c=\"中文😀\";\r\nrule q {\r\n require true; }";
    let error = format_source(source).expect_err("missing subject");
    assert_eq!(error.code, "MSPEC_SYNTAX");
    assert_eq!((error.line, error.column), (3, 2));
    assert_eq!(&source[error.span], "require");

    let source = "criterion c=\"中文😀\";\r\ncriterion d=\"😀\";💡";
    let error = format_source(source).expect_err("unexpected character");
    assert_eq!(error.code, "MSPEC_LEXICAL");
    assert_eq!((error.line, error.column), (2, 17));
    assert_eq!(&source[error.span], "💡");

    let source = "rule q {\r\n";
    let error = format_source(source).expect_err("unexpected EOF");
    assert_eq!(error.span, source.len()..source.len());
    assert_eq!((error.line, error.column), (2, 1));
}
