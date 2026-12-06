//! Exercises the local fixture inspector through the executable.

use std::process::{Command, Output};

use serde_json::Value;

fn inspect_memory(source_id: &str, version_id: &str) -> Output {
    let fixture = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../tests/contracts/historical-memory.json"
    );
    inspect_fixture(fixture, source_id, version_id)
}

fn inspect_fixture(fixture: &str, source_id: &str, version_id: &str) -> Output {
    let reference = serde_json::json!({
        "key": {
            "source_id": source_id,
            "native_key": {"kind": "id", "id": "subscription"}
        },
        "version_id": version_id
    });
    Command::new(env!("CARGO_BIN_EXE_memscope-server"))
        .arg("inspect-memory")
        .arg(fixture)
        .arg(reference.to_string())
        .output()
        .expect("run fixture inspector")
}

#[test]
fn inspect_memory_returns_the_requested_historical_version() {
    let output = inspect_memory("support-memory", "basic-observation");
    assert!(output.status.success());
    let result: Value = serde_json::from_slice(&output.stdout).expect("decode inspection result");
    assert_eq!(
        result["version"]["reference"]["version_id"],
        "basic-observation"
    );
    assert_eq!(
        result["version"]["captured_by"],
        serde_json::json!({"source_id": "support-memory", "event_id": "subscription-created"})
    );
    assert_eq!(result["captured_content"]["plan"], "Basic");
}

#[test]
fn inspect_memory_rejects_unknown_references() {
    for (source, version) in [
        ("support-memory", "unknown-version"),
        ("different-source", "basic-observation"),
    ] {
        let output = inspect_memory(source, version);
        assert!(!output.status.success());
        assert!(output.stdout.is_empty());
        assert_eq!(output.stderr, b"memory version absent from fixture\n");
    }
}

#[test]
fn inspect_memory_distinguishes_unavailable_content_from_a_captured_null() {
    let unavailable = inspect_memory("support-memory", "unavailable-observation");
    assert!(unavailable.status.success());
    let result: Value =
        serde_json::from_slice(&unavailable.stdout).expect("decode unavailable result");
    assert_eq!(result["version"]["content"]["status"], "unavailable");
    assert!(result.get("captured_content").is_none());

    let captured_null = inspect_memory("support-memory", "null-observation");
    assert!(captured_null.status.success());
    let result: Value = serde_json::from_slice(&captured_null.stdout).expect("decode null result");
    assert_eq!(result["version"]["content"]["status"], "available");
    assert_eq!(result.get("captured_content"), Some(&Value::Null));
}

#[test]
fn inspect_memory_rejects_conflicting_content_objects() {
    let fixture = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/fixtures/duplicate-content.json"
    );
    let output = inspect_fixture(fixture, "support-memory", "basic-observation");
    assert!(!output.status.success());
    assert!(output.stdout.is_empty());
    assert_eq!(
        output.stderr,
        b"fixture contains duplicate content references\n"
    );
}

#[test]
fn inspect_memory_rejects_invalid_evidence_links() {
    let fixture = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/fixtures/invalid-links.json"
    );
    for (version, error) in [
        (
            "other-source",
            "memory version and capture event have different sources\n",
        ),
        ("missing-content", "missing captured content\n"),
    ] {
        let output = inspect_fixture(fixture, "support-memory", version);
        assert!(!output.status.success());
        assert!(output.stdout.is_empty());
        assert_eq!(output.stderr, error.as_bytes());
    }
}
