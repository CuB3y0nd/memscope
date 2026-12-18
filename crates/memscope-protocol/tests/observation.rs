//! Cross-language observation fixtures.

use std::fs;
use std::path::Path;

use memscope_protocol::evidence::{ContentField, ContentRecord};
use memscope_protocol::observation::EventBatch;
use serde_json::{Value, json};

#[test]
fn round_trip_observations() {
    let directory = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/contracts");
    let mut fixtures: Vec<_> = fs::read_dir(directory)
        .expect("read shared contract fixtures")
        .map(|entry| entry.expect("read contract fixture entry").path())
        .filter(|path| {
            path.extension()
                .is_some_and(|extension| extension == "json")
        })
        .collect();
    fixtures.sort();
    assert!(!fixtures.is_empty(), "expected shared observation fixtures");

    for path in fixtures {
        let source = fs::read_to_string(&path).expect("read observation fixture");
        let batch: EventBatch = serde_json::from_str(&source).unwrap_or_else(|error| {
            panic!("{} does not match the protocol: {error}", path.display())
        });
        let expected: Value = serde_json::from_str(&source).expect("valid JSON fixture");
        assert_eq!(
            serde_json::to_value(batch).expect("serializable observations"),
            expected,
            "{} changes after a wire round trip",
            path.display()
        );
    }
}

#[test]
fn a_recall_hit_cannot_nominate_a_write_by_event_id() {
    let source = include_str!("../../../tests/contracts/observations.json");
    let mut batch: Value = serde_json::from_str(source).expect("valid fixture");
    let write = batch["events"][0]["event_id"].clone();
    let hit = &mut batch["events"][1]["payload"]["hits"][1];
    hit["mutation_event_id"] = write;
    assert!(serde_json::from_value::<EventBatch>(batch).is_err());
}

#[test]
fn task_output_preserves_json_values_independently_of_model_calls() {
    let source = include_str!("../../../tests/contracts/run-observations.json");
    let mut batch: Value = serde_json::from_str(source).expect("valid fixture");
    batch["events"][1]["payload"]["output"] = json!({
        "answer": "observed output",
        "details": {"verified": null},
    });
    let parsed: EventBatch = serde_json::from_value(batch.clone()).expect("structured output");
    assert_eq!(
        serde_json::to_value(parsed).expect("serialize output"),
        batch
    );

    for value in [
        json!(["returned item"]),
        json!("actual string result"),
        json!(4),
        json!(true),
    ] {
        batch["events"][1]["payload"]["output"] = value;
        let parsed: EventBatch = serde_json::from_value(batch.clone()).expect("actual JSON output");
        assert_eq!(
            serde_json::to_value(parsed).expect("serialize output"),
            batch
        );
    }

    batch["events"][1]["payload"]["model"] = json!("a different invocation");
    assert!(serde_json::from_value::<EventBatch>(batch).is_err());
}

#[test]
fn task_result_requires_an_observed_outcome() {
    let source = include_str!("../../../tests/contracts/run-observations.json");
    let mut batch: Value = serde_json::from_str(source).expect("valid fixture");
    batch["events"][1]["payload"]["outcome"] = json!("unknown");
    assert!(serde_json::from_value::<EventBatch>(batch.clone()).is_err());

    batch["events"][1]["payload"]
        .as_object_mut()
        .expect("object payload")
        .remove("outcome");
    assert!(serde_json::from_value::<EventBatch>(batch).is_err());
}

#[test]
fn invocation_requires_identity_and_uses_only_the_envelope_run() {
    let source = include_str!("../../../tests/contracts/run-observations.json");
    let mut batch: Value = serde_json::from_str(source).expect("valid fixture");
    let run = batch["events"][0]["run_id"].clone();
    batch["events"][0]["payload"]["run_id"] = run;
    assert!(serde_json::from_value::<EventBatch>(batch.clone()).is_err());

    let payload = batch["events"][0]["payload"]
        .as_object_mut()
        .expect("object payload");
    payload.remove("run_id");
    payload.remove("invocation_id");
    assert!(serde_json::from_value::<EventBatch>(batch).is_err());
}

#[test]
fn content_packets_preserve_declared_completeness_and_utf8() {
    let event_id = "267fe8b5-c430-45a5-9633-1979d018f4bc";
    let chunk = json!({
        "kind": "chunk",
        "event_id": event_id,
        "field": "task_output",
        "index": 0,
        "text": "證🙂",
    });
    let incomplete = json!({
        "schema_version": 1,
        "events": [],
        "contents": [{
            "kind": "manifest",
            "event_id": event_id,
            "field": "task_output",
            "byte_length": "7",
            "chunks": 1,
            "sha256": "a".repeat(64),
            "complete": false,
        }],
    });
    let batch: EventBatch = serde_json::from_value(incomplete.clone()).expect("manifest shape");
    assert_eq!(
        serde_json::to_value(batch).expect("encode manifest"),
        incomplete
    );

    let packets = json!({"schema_version": 1, "events": [], "contents": [chunk]});
    let batch: EventBatch = serde_json::from_value(packets.clone()).expect("chunk shape");
    let [ContentRecord::Chunk(part)] = batch.contents.as_slice() else {
        panic!("expected a content chunk");
    };
    assert_eq!(part.field, ContentField::TaskOutput);
    assert_eq!(part.text.len(), 7);
    assert_eq!(serde_json::to_value(batch).expect("encode chunk"), packets);
}
