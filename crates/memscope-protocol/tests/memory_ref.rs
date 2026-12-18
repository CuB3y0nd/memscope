//! Checks the JSON identity contract for resolved memory references.

use memscope_protocol::evidence::{Generation, MemoryRef};
use serde_json::json;

#[test]
fn generation_round_trips_as_a_decimal_string_without_losing_precision() {
    for (number, expected) in [
        (0, "0"),
        (9_007_199_254_740_993, "9007199254740993"),
        (u64::MAX, "18446744073709551615"),
    ] {
        let wire = json!(expected);
        let decoded: Generation = serde_json::from_value(wire.clone()).expect("decode generation");
        assert_eq!(decoded, Generation(number));
        assert_eq!(
            serde_json::to_value(decoded).expect("encode generation"),
            wire
        );
    }
}

#[test]
fn generation_rejects_noncanonical_or_out_of_range_values() {
    for wire in [
        json!(1),
        json!("01"),
        json!("+1"),
        json!("18446744073709551616"),
    ] {
        assert!(serde_json::from_value::<Generation>(wire).is_err());
    }
}

#[test]
fn memory_ref_preserves_structured_native_identity() {
    for native_key in [
        json!({"kind": "namespaced", "namespace": ["tenant/a", "support"], "key": "plan"}),
        json!({"kind": "composite", "parts": ["tenant/a", "support/plan"]}),
    ] {
        let wire = json!({
            "key": {
                "source_id": "support-memory",
                "native_key": native_key,
                "generation": "9007199254740993"
            },
            "version_id": "historical-version"
        });
        let reference: MemoryRef = serde_json::from_value(wire.clone()).expect("decode MemoryRef");
        assert_eq!(
            serde_json::to_value(reference).expect("encode MemoryRef"),
            wire
        );
    }
}
