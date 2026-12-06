//! Cross-language observation fixtures.

use memscope_protocol::EventBatch;
use serde_json::Value;

#[test]
fn round_trip_observations() {
    let source = include_str!("../../../tests/contracts/observations.json");
    let batch: EventBatch = serde_json::from_str(source).expect("valid observation contract");
    let expected: Value = serde_json::from_str(source).expect("valid JSON fixture");
    assert_eq!(
        serde_json::to_value(batch).expect("serializable observations"),
        expected
    );
}
