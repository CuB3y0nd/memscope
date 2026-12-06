//! Cross-language observation fixtures.

use memscope_protocol::EventBatch;
use serde_json::{Value, json};

#[test]
fn round_trip_observations() {
    for source in [
        include_str!("../../../tests/contracts/observations.json"),
        include_str!("../../../tests/contracts/run-observations.json"),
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
