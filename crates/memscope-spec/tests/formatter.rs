//! Source grammar and formatter conformance through the public entry point.

use memscope_spec::{MAX_SOURCE_BYTES, format_source};

#[test]
fn formats_the_authorization_rule_and_retains_comment_and_escape_order() {
    let source = r#"import defaults; // approval context
criterion allowed="quoted: \"yes\""; // retained
rule recall_authorization{on Retrieval as e;
let hits=e.payload.hits;
when e.request_context!=null;
require all hit in hits {
facts.at(table:facts.memory_acl,key:{principal:e.request_context.principal,action:"memory.read",memory:hit.memory.key},time:e.occurred_at).decision=="allow"
};}
"#;
    let formatted = format_source(source).expect("format authorized syntax");
    assert_eq!(
        formatted,
        r#"import defaults; // approval context

criterion allowed = "quoted: \"yes\""; // retained

rule recall_authorization {
    on Retrieval as e;

    let hits = e.payload.hits;

    when e.request_context != null;

    require all hit in hits {
        facts.at(
            table: facts.memory_acl,
            key: {
                principal: e.request_context.principal,
                action: "memory.read",
                memory: hit.memory.key,
            },
            time: e.occurred_at,
        ).decision == "allow"
    };
}
"#,
    );
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
}

#[test]
fn supports_static_postfix_and_named_fields_with_reserved_spellings() {
    let source = r#"rule q { on Retrieval as e;
        let names = map x in e["python-version"] { x.rule };
        require exists n in names { !semantic.satisfies(criterion: label, actual: n) };
        require (-2 + 0.25) >= -3.0 && e.true != null;
    }"#;
    let formatted = format_source(source).expect("complete structural grammar");
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
    assert!(formatted.contains("e[\"python-version\"]"));
    assert!(formatted.contains("criterion: label,"));
}

#[test]
fn rejects_noncanonical_productions_and_points_to_the_failure() {
    for expression in [
        "a < b < c",
        "a == b == c",
        "facts.at(source)",
        "a[dynamic]",
        "a.rule()",
        "1.1e3",
        "null()",
        "\"\\q\"",
        "e;",
        "a = b",
    ] {
        let source = format!("rule demo {{\n on Retrieval as e;\n require {expression};\n}}");
        let error = format_source(&source).expect_err(expression);
        assert_eq!(error.line, 3, "{expression}");
        assert!(error.column >= 10, "{expression}");
    }
    for module in [
        "rule empty { on Retrieval as e; }",
        "rule order { on Retrieval as e; require true; when true; }",
        "criterion sample = \"example\"; import misplaced;",
        "rule let { on TaskResult as e; require true; }",
        "rule case { on TaskResult as e; require true; let after = true; }",
    ] {
        assert!(format_source(module).is_err(), "{module}");
    }
}

#[test]
fn bounds_input_and_recursion_and_wraps_large_expressions() {
    assert!(format_source(&" ".repeat(MAX_SOURCE_BYTES + 1)).is_err());
    let nested = format!(
        "rule depth {{ on Retrieval as e; require {}true{}; }}",
        "(".repeat(160),
        ")".repeat(160)
    );
    assert!(format_source(&nested).is_err());
    let terms = ["some_long_named_expression"; 10].join(" && ");
    let source = format!("rule example {{ on Retrieval as e; require {terms}; }}");
    let formatted = format_source(&source).expect("format long expression");
    assert!(formatted.contains("\n        && "));
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
}

#[test]
fn preserves_trivia_across_crlf_and_between_tokens() {
    let source = "rule a {\r\n on Retrieval as e; // scope\r\n require count(items: e.payload // still the same field\r\n .hits) > 0;\r\n // end of rule\r\n}\r\n";
    let formatted = format_source(source).expect("format comments");
    assert_eq!(format_source(&formatted).expect("format twice"), formatted);
    for comment in ["// scope", "// still the same field", "// end of rule"] {
        assert_eq!(formatted.matches(comment).count(), 1);
    }
    assert!(!formatted.contains('\r'));
}
