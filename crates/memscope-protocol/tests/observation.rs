//! Cross-language observation fixtures.

use memscope_protocol::EventBatch;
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
