//! Preflight independent fact declarations through the public CLI.

use std::fs;
use std::os::unix::fs::symlink;
use std::path::PathBuf;

use super::{MANIFEST, Project};

const FACT_DECLARATIONS: &str = r#"
[schemas.memory_expectation]
file = "schemas/memory-expectation.json"

[facts.memory_expectation]
key = { snapshot = "SnapshotRef" }
schema = "memory_expectation"
source = "approved-independent-evaluation"
"#;

const EXPECTATION_SCHEMA: &str = r#"{
  "type": "object",
  "properties": {
    "required": {"type": "array", "items": {"type": "string"}}
  },
  "required": ["required"],
  "additionalProperties": false
}
"#;

fn fact_project() -> Project {
    let project = Project::new();
    fs::create_dir(project.0.join("schemas")).expect("create schema directory");
    project
}

impl Project {
    fn write_schema(&self, source: &str) -> PathBuf {
        let path = self.0.join("schemas/memory-expectation.json");
        fs::write(&path, source).expect("write the schema file");
        path
    }
}

#[test]
fn checks_the_declared_value_schema_and_fact_key_without_importing_facts() {
    let project = fact_project();
    let schema = project.write_schema(EXPECTATION_SCHEMA);

    let output = project.check(&format!("{MANIFEST}{FACT_DECLARATIONS}"));
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(
        output.stdout,
        b"Modules checked: 2\nRule bindings checked: 1\nSchemas checked: 1\nFact tables checked: 1\n"
    );
    assert_eq!(
        fs::read_to_string(schema).expect("read schema"),
        EXPECTATION_SCHEMA,
    );
}

#[test]
fn checks_composite_fact_keys_and_closed_nullable_schemas() {
    let project = fact_project();
    project.write_schema(
        r#"{
            "type": "object",
            "properties": {
                "decision": {"type": "string", "enum": ["allow", "deny", "\uD83D\uDE00"]},
                "active": {"type": "boolean", "enum": [true, false]},
                "actor": {"type": ["null","string"], "x-memspec-type": "RunId"},
                "limit": {"type": "integer", "enum": [-9223372036854775808, 9223372036854775807]},
                "scale": {"type": ["number","null"], "enum": [1.234567891, 1e-9, null]}
            },
            "required": ["decision"],
            "additionalProperties": false
        }"#,
    );
    let declarations = FACT_DECLARATIONS.replace(
        r#"snapshot = "SnapshotRef""#,
        r#"principal = "PrincipalRef", require = "String", memory = "MemoryKey", at = "Timestamp", invocation = "InvocationId""#,
    );
    let output = project.check(&format!("{MANIFEST}{declarations}"));
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
}

#[test]
fn domain_object_schemas_match_the_required_wire_fields() {
    const PRINCIPAL: &str = r#"{
        "type": "object",
        "x-memspec-type": "PrincipalRef",
        "properties": {"issuer": {"type": "string"}, "subject": {"type": "string"}},
        "required": ["issuer", "subject"],
        "additionalProperties": false
    }"#;
    const KEY: &str = r#"{
        "type": "object",
        "x-memspec-type": "MemoryKey",
        "properties": {
            "source_id": {"type": "string"},
            "native_key": {
                "type": "object",
                "properties": {"kind":{"type":"string","enum":["id"]}, "id":{"type":"string"}},
                "required": ["kind","id"],
                "additionalProperties": false
            },
            "generation": {"type": "string", "enum": ["0","18446744073709551615"]}
        },
        "required": ["source_id", "native_key"],
        "additionalProperties": false
    }"#;
    let project = fact_project();
    let manifest = format!("{MANIFEST}{FACT_DECLARATIONS}");
    for source in [PRINCIPAL, KEY] {
        project.write_schema(source);
        let output = project.check(&manifest);
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
    for (source, expected) in [
        (
            r#"{"type":"object","x-memspec-type":"PrincipalRef","properties":{},"additionalProperties":false}"#.to_owned(),
            "PrincipalRef",
        ),
        (
            PRINCIPAL.replace(r#""issuer", "subject""#, r#""issuer""#),
            "subject",
        ),
        (
            r#"{"type":"object","x-memspec-type":"MemoryKey","properties":{},"additionalProperties":false}"#.to_owned(),
            "MemoryKey",
        ),
        (
            KEY.replace(r#""source_id": {"type": "string"}"#, r#""source_id": {"type": "integer"}"#),
            "source_id",
        ),
        (
            KEY.replace(r#""0","18446744073709551615""#, r#""00","18446744073709551616""#),
            "generation",
        ),
    ] {
        project.write_schema(&source);
        let output = project.check(&manifest);
        assert!(!output.status.success(), "{source}");
        let message = String::from_utf8_lossy(&output.stderr);
        assert!(message.contains(expected), "{message}");
    }
}

#[test]
fn rejects_invalid_fact_signatures_and_missing_schema_files() {
    let project = fact_project();
    let manifest = format!("{MANIFEST}{FACT_DECLARATIONS}");
    let missing = project.check(&manifest);
    assert!(!missing.status.success());
    assert!(
        String::from_utf8_lossy(&missing.stderr)
            .contains("cannot resolve schemas/memory-expectation.json")
    );

    project.write_schema(EXPECTATION_SCHEMA);
    for (before, after, expected) in [
        (
            r#"schema = "memory_expectation""#,
            r#"schema = "unknown""#,
            "fact table refers to an undeclared schema",
        ),
        (
            r#"key = { snapshot = "SnapshotRef" }"#,
            "key = {}",
            "fact table key must name fields",
        ),
        (
            "snapshot =",
            "\"not-a-field\" =",
            "invalid fact table key field name",
        ),
        (
            "SnapshotRef",
            "CustomerMemory",
            "unknown fact table key type",
        ),
        (
            "approved-independent-evaluation",
            " ",
            "fact table source must be nonempty text",
        ),
    ] {
        let result = project.check(&manifest.replace(before, after));
        assert!(!result.status.success());
        let message = String::from_utf8_lossy(&result.stderr);
        assert!(
            message.contains("memscope.toml:") && message.contains(expected),
            "{message}"
        );
    }
}

#[test]
fn rejects_unbounded_ambiguous_or_unsupported_schema_declarations() {
    let project = fact_project();
    let manifest = format!("{MANIFEST}{FACT_DECLARATIONS}");
    for (source, expected) in [
        (
            r#"{"type":"string","$ref":"https://example.invalid/schema"}"#,
            "unknown field `$ref`",
        ),
        (
            r#"{"type":"string","oneOf":[{"type":"string"}]}"#,
            "unknown field `oneOf`",
        ),
        (
            r#"{"type":"object","properties":{},"additionalProperties":true}"#,
            "additionalProperties to false",
        ),
        (
            r#"{"type":"object","properties":{},"required":["missing"],"additionalProperties":false}"#,
            "required property \"missing\" is not declared",
        ),
        (
            r#"{"type":"object","properties":{"field":{"type":"string"},"field":{"type":"number"}},"additionalProperties":false}"#,
            "duplicate schema property \"field\"",
        ),
        (
            r#"{"type":"object","properties":{"field":{"type":"string"}},"required":["field","field"],"additionalProperties":false}"#,
            "duplicate required property \"field\"",
        ),
        (
            r#"{"type":"string","type":"number"}"#,
            "duplicate field `type`",
        ),
        (r#"{"type":"array"}"#, "array schemas must declare items"),
        (r#"{"type":"string","items":null}"#, "invalid type"),
        (
            r#"{"type":["string","integer"]}"#,
            "two-element union with null",
        ),
        (
            r#"{"type":"string","enum":["allow",false]}"#,
            "matching one base scalar type",
        ),
        (
            r#"{"type":"string","enum":["\uD800"]}"#,
            "matching one base scalar type",
        ),
        (
            r#"{"type":"integer","enum":[9223372036854775808]}"#,
            "matching one base scalar type",
        ),
        (
            r#"{"type":"number","enum":[1e-10]}"#,
            "matching one base scalar type",
        ),
        (
            r#"{"type":"number","enum":[1e18]}"#,
            "matching one base scalar type",
        ),
        (
            r#"{"type":"string","x-memspec-type":"UnknownRef"}"#,
            "unknown x-memspec-type",
        ),
        (
            r#"{"type":"string","x-memspec-type":"PrincipalRef"}"#,
            "wrong JSON base type",
        ),
    ] {
        project.write_schema(source);
        let output = project.check(&manifest);
        assert!(!output.status.success(), "{source}");
        let message = String::from_utf8_lossy(&output.stderr);
        assert!(
            message.contains("memory-expectation.json:") && message.contains(expected),
            "{message}"
        );
    }
    project.write_schema(&" ".repeat(256 * 1024 + 1));
    let output = project.check(&manifest);
    assert!(!output.status.success());
    assert!(
        String::from_utf8_lossy(&output.stderr)
            .contains("memory-expectation.json: file exceeds its byte limit")
    );
}

#[test]
fn requires_contained_schema_paths_and_rejects_duplicate_sources() {
    let project = fact_project();
    let outside = fact_project();
    let external_schema = outside.write_schema(EXPECTATION_SCHEMA);
    symlink(&external_schema, project.0.join("schemas/escape.json"))
        .expect("create escaping schema link");
    let manifest = format!("{MANIFEST}{FACT_DECLARATIONS}");
    for invalid in [
        format!(
            "../{}/schemas/memory-expectation.json",
            outside.0.file_name().expect("directory").display(),
        ),
        external_schema.display().to_string(),
        "schemas/escape.json".to_owned(),
    ] {
        let output = project.check(&manifest.replace("schemas/memory-expectation.json", &invalid));
        assert!(!output.status.success());
        let message = String::from_utf8_lossy(&output.stderr);
        assert!(
            message.contains("memscope.toml:") && message.contains("contained in the project"),
            "{message}"
        );
    }

    let schema = project.write_schema(EXPECTATION_SCHEMA);
    symlink(&schema, project.0.join("schemas/alias.json")).expect("create alias to schema");
    let duplicate = format!("{manifest}\n[schemas.other]\nfile = \"schemas/alias.json\"\n");
    let output = project.check(&duplicate);
    assert!(!output.status.success());
    assert!(String::from_utf8_lossy(&output.stderr).contains("schema file is already declared"));
}
