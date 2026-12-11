//! Cross-language observation fixtures.

use memscope_protocol::{ContentField, ContentRecord, EventBatch};
use serde_json::{Value, json};

#[test]
fn round_trip_observations() {
    for source in [
        include_str!("../../../tests/contracts/observations.json"),
        include_str!("../../../tests/contracts/run-observations.json"),
        include_str!("../../../tests/contracts/task-start-observations.json"),
        include_str!("../../../tests/contracts/task-authentication-observations.json"),
        include_str!("../../../tests/contracts/snapshot-observations.json"),
        include_str!("../../../tests/contracts/extraction-observations.json"),
        include_str!("../../../tests/contracts/deletion-observations.json"),
        include_str!("../../../tests/contracts/version-transitions.json"),
    ] {
        let batch: EventBatch = serde_json::from_str(source).expect("valid observation contract");
        let expected: Value = serde_json::from_str(source).expect("valid JSON fixture");
        assert_eq!(
            serde_json::to_value(batch).expect("serializable observations"),
            expected
        );
    }
}

#[test]
fn task_output_preserves_target_fields_and_requires_an_object() {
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

    batch["events"][1]["payload"]["output"] = json!(["unstructured"]);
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
