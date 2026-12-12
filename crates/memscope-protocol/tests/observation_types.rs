//! Static domain views are independent of the events a deployment can capture.

use memscope_protocol::ObservationField::{Collection, Value};
use memscope_protocol::ObservationType::{
    Captured, ContentRef, Enum, Event, Object, Payload, Reference, UInt,
};
use memscope_protocol::{
    OBSERVATION_EVENT_KINDS, ObservationType, TaskOutcome, observation_enum_members,
};

#[test]
fn event_kinds_narrow_the_payload_to_the_declared_fields() {
    let examples = [
        ("Operation", "status", Value(Enum("OperationStatus"))),
        ("StateObserved", "snapshot", Value(Reference("SnapshotRef"))),
        ("Mutation", "changes", Collection(Object("MemoryChange"))),
        ("Retrieval", "hits", Collection(Object("RecallHit"))),
        ("RecallState", "state", Value(ContentRef)),
        ("TaskStarted", "input", Value(Captured)),
        (
            "ContextUse",
            "memories",
            Collection(Object("ContextMemory")),
        ),
        ("TaskResult", "outcome", Value(Enum("TaskOutcome"))),
        (
            "ConfigurationChanged",
            "after",
            Value(Reference("ConfigRef")),
        ),
    ];
    assert_eq!(examples.len(), OBSERVATION_EVENT_KINDS.len());
    for (kind, name, field) in examples {
        assert_eq!(Event(kind).field("payload"), Some(Value(Payload(kind))));
        assert_eq!(Payload(kind).field(name), Some(field));
    }
    assert_eq!(Payload("Retrieval").field("output"), None);
    assert_eq!(Event("ExperimentResult").field("payload"), None);
}

#[test]
fn optional_fields_preserve_the_type_of_each_value_or_slot() {
    assert_eq!(
        Object("MemoryChange").field("after"),
        Some(Collection(Object("MemoryObservation")))
    );
    assert_eq!(
        Object("MemoryObservation").field("key"),
        Some(Value(Reference("MemoryKey")))
    );
    assert_eq!(
        Reference("MemoryKey").field("generation"),
        Some(Value(UInt))
    );
}

#[test]
fn task_outcome_constants_resolve_to_the_captured_outcomes() {
    let (_, members) = observation_enum_members("TaskOutcome").expect("registered task outcomes");
    assert_eq!(members.len(), 3);
    for (name, outcome) in [
        ("Completed", TaskOutcome::Completed),
        ("Failed", TaskOutcome::Failed),
        ("Cancelled", TaskOutcome::Cancelled),
    ] {
        assert!(members.contains(&name));
        assert_eq!(TaskOutcome::from_member(name), Some(outcome));
    }
    assert_eq!(TaskOutcome::from_member("completed"), None);
    assert_eq!(TaskOutcome::from_member("Unknown"), None);
}

#[test]
fn fixed_names_include_evidence_references_and_check_types() {
    for name in [
        "ContextFragmentRef",
        "ObservationEvent",
        "OperationInputRef",
        "CheckResult",
        "CheckOutcome",
        "TaskOutcome",
        "EventKind",
    ] {
        assert!(ObservationType::is_name(name), "{name}");
    }
    assert!(!ObservationType::is_name("check_result"));
    assert!(!ObservationType::is_name("Criterion"));
}
