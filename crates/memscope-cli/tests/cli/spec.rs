//! Static source checks through the local, database-free CLI.

use std::fs;
use std::path::PathBuf;

use memscope_spec::MAX_SOURCE_BYTES;

use super::invoke;

/// Isolate each command's source files from other tests.
fn source_directory() -> PathBuf {
    let dir = std::env::temp_dir().join(format!("memscope-spec-{}", uuid::Uuid::new_v4()));
    fs::create_dir(&dir).expect("private source directory");
    dir
}

#[test]
fn checks_one_source_without_writing_or_registering_anything() {
    let dir = source_directory();
    let file = dir.join("answers.mspec");
    let path = file.to_str().expect("UTF-8 fixture path");
    let source = r#"criterion accurate = "Respect the reference";
rule answer(reference: Collection<String>) {
    on TaskResult as task;
    require semantic.satisfies(actual: content.text(task.payload.output),
        evidence: reference, criterion: accurate);
}"#;
    fs::write(&file, source).expect("source file");
    let output = invoke(&["spec", "check", path]);
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let summary = String::from_utf8(output.stdout).expect("source summary");
    for item in [
        "answer",
        "TaskResult",
        "reference",
        "semantic.satisfies",
        "CAPABILITY_GAP",
        "content.text",
    ] {
        assert!(summary.contains(item), "{summary}");
    }
    assert_eq!(fs::read_to_string(&file).expect("original"), source);
    assert_eq!(fs::read_dir(&dir).expect("directory").count(), 1);
    assert!(
        !invoke(&["spec", "check", "--manifest", path])
            .status
            .success()
    );
    assert!(
        !invoke(&["spec", "check", dir.to_str().unwrap()])
            .status
            .success()
    );

    fs::write(
        &file,
        "rule x {\r\n on TaskResult as t;\r\n require t.payload.invalid;\r\n}",
    )
    .unwrap();
    let failed = invoke(&["spec", "check", path]);
    assert!(!failed.status.success());
    assert!(failed.stdout.is_empty());
    let message = String::from_utf8_lossy(&failed.stderr);
    assert!(message.contains("answers.mspec:3:20:"), "{message}");
    assert!(message.contains("MSPEC_FIELD"), "{message}");
    fs::remove_dir_all(&dir).expect("cleanup");
}

#[test]
fn check_and_format_enforce_the_same_utf8_byte_limit_without_truncating_files() {
    let dir = source_directory();
    let file = dir.join("limits.mspec");
    let path = file.to_str().expect("UTF-8 fixture path");
    let at_limit = format!("//{}é\n", "a".repeat(MAX_SOURCE_BYTES - "//é\n".len()));
    let oversized = format!("{at_limit}\n");
    // The extra byte read to detect overflow is only the start of this UTF-8 character.
    let split_character = format!("{at_limit}é");

    for command in ["check", "fmt"] {
        fs::write(&file, &at_limit).expect("write source at the byte limit");
        let accepted = invoke(&["spec", command, path]);
        assert!(
            accepted.status.success(),
            "{command}: {}",
            String::from_utf8_lossy(&accepted.stderr)
        );
        assert_eq!(fs::read(&file).unwrap(), at_limit.as_bytes());

        for (bytes, diagnostic) in [
            (oversized.as_bytes(), "MSPEC_LIMIT"),
            (split_character.as_bytes(), "MSPEC_LIMIT"),
            (b"//\xff\n".as_slice(), "1:3: MSPEC_ENCODING"),
        ] {
            fs::write(&file, bytes).expect("write invalid source");
            let rejected = invoke(&["spec", command, path]);
            let message = String::from_utf8_lossy(&rejected.stderr);
            assert!(
                !rejected.status.success(),
                "{command} accepted {diagnostic}"
            );
            assert!(message.contains("limits.mspec"), "{message}");
            assert!(message.contains(diagnostic), "{message}");
            assert_eq!(fs::read(&file).unwrap(), bytes);
        }
    }
    fs::remove_dir_all(&dir).expect("cleanup");
}

#[test]
fn a_recall_rule_selects_its_semantic_request_from_the_observed_slots() {
    let directory = source_directory();
    let rule = directory.join("recall.mspec");
    let fixture = directory.join("observed.json");
    fs::write(
        &rule,
        include_str!("../../../../benchmarks/rules/recall-sufficiency.mspec"),
    )
    .expect("write rule source");
    fs::write(
        &fixture,
        serde_json::json!({
            "rule": "recall_sufficiency",
            "subject": {
                "source_id": "observed-backend",
                "complete": true,
                "observation": {
                    "event_id": "3f827d70-cb2d-4edb-a1c0-48054256b1c1",
                    "payload": {
                        "kind": "retrieval",
                        "query": "Where is the asset?",
                        "hits": [{
                            "native_id": "asset-location",
                            "text": "The asset is behind the east door.",
                            "mutation_event_id": null
                        }]
                    }
                }
            },
            "input": {
                "parameter": "required",
                "complete": true,
                "texts": ["The asset is on the east side."]
            },
            "expected": "inconclusive"
        })
        .to_string(),
    )
    .expect("write frozen fixture");
    let output = invoke(&[
        "spec",
        "test",
        rule.to_str().expect("source path"),
        "--fixtures",
        fixture.to_str().expect("fixture path"),
    ]);
    fs::remove_dir_all(&directory).expect("remove fixture");
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let result: serde_json::Value = serde_json::from_slice(&output.stdout).expect("evaluation");
    assert_eq!(result["outcome"], "inconclusive");
    assert_eq!(
        result["semantic_requests"][0]["actual"][0],
        "The asset is behind the east door."
    );
    assert_eq!(
        result["semantic_requests"][0]["evidence"][0],
        "The asset is on the east side."
    );
    assert_eq!(
        result["semantic_requests"][0]["criterion_name"],
        "recalled_requirement"
    );
}
