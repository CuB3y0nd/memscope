//! JSON identities for native generations and exact observation positions.

use memscope_protocol::coverage::ProducerSequence;
use memscope_protocol::evidence::{Generation, JournalPosition, MemoryRef};
use serde_json::json;

#[test]
fn decimal_identifiers_respect_their_own_wire_ranges() {
    for value in ["0", "9007199254740993", "9223372036854775807"] {
        let wire = json!(value);
        let sequence: ProducerSequence = serde_json::from_value(wire.clone()).unwrap();
        let cut: JournalPosition = serde_json::from_value(wire.clone()).unwrap();
        let generation: Generation = serde_json::from_value(wire.clone()).unwrap();
        assert_eq!(sequence.get(), cut.get());
        assert_eq!(u64::try_from(cut.get()).unwrap(), generation.0);
        assert_eq!(json!(sequence), wire);
        assert_eq!(json!(cut), wire);
        assert_eq!(json!(generation), wire);
    }
    let max = json!("18446744073709551615");
    assert!(serde_json::from_value::<ProducerSequence>(max.clone()).is_err());
    assert!(serde_json::from_value::<JournalPosition>(max.clone()).is_err());
    assert_eq!(
        serde_json::from_value::<Generation>(max).unwrap(),
        Generation(u64::MAX)
    );
}

#[test]
fn noncanonical_or_overflowing_decimal_identifiers_are_rejected() {
    for wire in [
        json!(1),
        json!(""),
        json!("01"),
        json!("+1"),
        json!("-0"),
        json!("-1"),
        json!("0 "),
        json!("18446744073709551616"),
    ] {
        assert!(serde_json::from_value::<ProducerSequence>(wire.clone()).is_err());
        assert!(serde_json::from_value::<JournalPosition>(wire.clone()).is_err());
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
