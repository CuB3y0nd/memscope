//! Fixed, read-only Memory IR views for static field and enum resolution.
//!
//! These describe resolved observations. Each source can supply only the
//! evidence its capture and resolution contracts support. Recognizing a field
//! grants no access to a value or assurance that it was captured.

use super::TaskOutcome;
use ObservationField::{Collection, Value};

/// Revision of the static domain types, independent of the event wire schema.
/// Increment for changes to event names, field types, or enum members.
pub const OBSERVATION_TYPES_VERSION: u32 = 1;

/// Event kinds that narrow an envelope to a particular payload.
pub const OBSERVATION_EVENT_KINDS: &[&str] = &[
    "Operation",
    "StateObserved",
    "Mutation",
    "Retrieval",
    "RecallState",
    "TaskStarted",
    "ContextUse",
    "TaskResult",
    "ConfigurationChanged",
];

/// Closed namespaces for enum constants. Values are never inferred from observed strings.
const ENUMS: &[(&str, &[&str])] = &[
    ("EventKind", OBSERVATION_EVENT_KINDS),
    (
        "TaskOutcome",
        &[
            TaskOutcome::Completed.member_name(),
            TaskOutcome::Failed.member_name(),
            TaskOutcome::Cancelled.member_name(),
        ],
    ),
    (
        "CoverageStatus",
        &["Complete", "Pending", "Partial", "Unknown", "Unavailable"],
    ),
    (
        "OperationStatus",
        &[
            "Requested",
            "Returned",
            "Committed",
            "Failed",
            "Cancelled",
            "Unknown",
        ],
    ),
    (
        "ActorRole",
        &[
            "Initiator",
            "Executor",
            "ContentAuthor",
            "Delegator",
            "Approver",
        ],
    ),
    (
        "IdentityBasis",
        &[
            "AuthenticatedContext",
            "BackendAssertion",
            "CallerAssertion",
            "Inferred",
        ],
    ),
];

/// Resolve only registered namespaces and exact members.
#[must_use]
pub fn observation_enum_members(
    namespace: &str,
) -> Option<(&'static str, &'static [&'static str])> {
    ENUMS.iter().copied().find(|(name, _)| *name == namespace)
}

impl TaskOutcome {
    /// Exact domain spelling, distinct from the serialized event value.
    const fn member_name(self) -> &'static str {
        match self {
            Self::Completed => "Completed",
            Self::Failed => "Failed",
            Self::Cancelled => "Cancelled",
        }
    }

    /// Resolve a domain enum member to the outcome used in captured evidence.
    #[must_use]
    pub fn from_member(member: &str) -> Option<Self> {
        [Self::Completed, Self::Failed, Self::Cancelled]
            .into_iter()
            .find(|outcome| outcome.member_name() == member)
    }
}

/// Cardinality and element type of a read-only field. Optional values keep
/// their underlying type regardless of their availability in one observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ObservationField {
    /// A single field value.
    Value(ObservationType),
    /// A collection of slots with one shared element type.
    Collection(ObservationType),
}

/// The type of an observation or a single field or collection element.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ObservationType {
    /// Boolean value.
    Bool,
    /// Signed 64-bit integer.
    Int,
    /// Unsigned protocol integer.
    UInt,
    /// Finite native floating-point value.
    Float,
    /// Exact Unicode text.
    Text,
    /// Instant with a known time basis.
    Timestamp,
    /// Observed content, possibly unavailable.
    Captured,
    /// Reference that requires an authorized owner and slot to resolve.
    ContentRef,
    /// Named enum whose values compare only within the same family.
    Enum(&'static str),
    /// Typed identity, never constructed from an arbitrary string.
    Reference(&'static str),
    /// Structured fields with no implicit equality.
    Object(&'static str),
    /// Envelope narrowed by the subject or a static event query.
    Event(&'static str),
    /// Variant-specific fields of an envelope.
    Payload(&'static str),
}

impl ObservationType {
    /// Return whether a name already denotes a fixed domain type.
    #[must_use]
    pub fn is_name(name: &str) -> bool {
        OBSERVATION_EVENT_KINDS.contains(&name)
            || observation_enum_members(name).is_some()
            || matches!(
                name,
                "Bool"
                    | "Int"
                    | "UInt"
                    | "Float"
                    | "String"
                    | "Timestamp"
                    | "Duration"
                    | "CapturedContent"
                    | "ContentRef"
                    | "EventEnvelope"
                    | "RequestContext"
                    | "BusinessTime"
                    | "MemoryObservation"
                    | "MemoryKey"
                    | "NativeKey"
                    | "MemoryChange"
                    | "MemoryVersion"
                    | "MemoryRef"
                    | "PrincipalRef"
                    | "EventRef"
                    | "RecallRef"
                    | "EvidenceRef"
                    | "SnapshotRef"
                    | "ConfigRef"
                    | "RecallHit"
                    | "ContextMemory"
                    | "ContextOrigin"
                    | "VersionTransition"
                    | "MemoryDerivation"
                    | "ActorAttribution"
                    | "SourceId"
                    | "EventId"
                    | "OperationId"
                    | "SessionId"
                    | "RunId"
                    | "InvocationId"
                    | "VersionId"
                    | "ProducerId"
                    | "ProducerEpoch"
                    | "BackendCursor"
                    | "DerivationSource"
                    | "ObservationEvent"
                    | "ContextFragmentRef"
                    | "OperationInputRef"
                    | "ExecutionRef"
                    | "ExperimentRef"
                    | "RuleRef"
                    | "CheckId"
                    | "CheckResult"
                    | "CheckOutcome"
                    | "JournalPosition"
            )
    }

    /// Resolve a fixed field on this domain type. An unknown field, including
    /// one from a different event variant, has no type.
    #[must_use]
    pub fn field(self, name: &str) -> Option<ObservationField> {
        use ObservationType::{
            Bool, Captured, ContentRef, Enum, Event, Float, Object, Payload, Reference, Text,
            Timestamp, UInt,
        };

        if let Event(kind) = self
            && !OBSERVATION_EVENT_KINDS.contains(&kind)
        {
            return None;
        }
        Some(match (self, name) {
            (Event(kind), "payload") => Value(Payload(kind)),
            (Event(_), "schema_version" | "sequence")
            | (Reference("MemoryKey"), "generation")
            | (Object("ContextMemory"), "message_index")
            | (Reference("RecallRef"), "hit_index") => Value(UInt),
            (Event(_), "occurred_at" | "observed_at") | (Object("BusinessTime"), "instant") => {
                Value(Timestamp)
            }
            (Event(_), "event_id") | (Reference("EventRef"), "event_id") => {
                Value(Reference("EventId"))
            }
            (Event(_), "source_id") | (Reference("EventRef" | "MemoryKey"), "source_id") => {
                Value(Reference("SourceId"))
            }
            (Event(_), "producer_id") => Value(Reference("ProducerId")),
            (Event(_), "producer_epoch") => Value(Reference("ProducerEpoch")),
            (Event(_), "operation_id") => Value(Reference("OperationId")),
            (Event(_), "run_id") => Value(Reference("RunId")),
            (Event(_), "session_id") => Value(Reference("SessionId")),
            (Event(_), "backend_position") => Value(Object("BackendCursor")),
            (Event(_), "request_context") => Value(Object("RequestContext")),
            (Object("RequestContext"), "principal") | (Object("ActorAttribution"), "actor") => {
                Value(Reference("PrincipalRef"))
            }
            (Object("RequestContext"), "business_time") => Value(Object("BusinessTime")),
            (Object("RequestContext"), "authentication_evidence")
            | (Object("BusinessTime"), "basis") => Value(Reference("EvidenceRef")),
            (Object("RequestContext"), "attribution") => Collection(Object("ActorAttribution")),
            (Object("ActorAttribution"), "role") => Value(Enum("ActorRole")),
            (Object("ActorAttribution"), "basis") => Value(Enum("IdentityBasis")),
            (Object("ActorAttribution"), "evidence")
            | (Payload("Operation"), "inputs" | "outputs")
            | (Payload("TaskResult"), "business_evidence") => Collection(Reference("EvidenceRef")),
            (Object("BusinessTime"), "date" | "timezone")
            | (Reference("PrincipalRef"), "issuer" | "subject")
            | (Payload("Operation"), "name") => Value(Text),
            (Payload("Operation"), "status") => Value(Enum("OperationStatus")),
            (Payload("Retrieval"), "hits") => Collection(Object("RecallHit")),
            (Payload("Retrieval"), "ranked") => Value(Bool),
            (Payload("Retrieval"), "filter")
            | (Payload("RecallState"), "state")
            | (Object("MemoryObservation"), "native_metadata") => Value(ContentRef),
            (Object("RecallHit"), "score") => Value(Float),
            (Object("RecallHit") | Payload("RecallState"), "memory") => {
                Value(Object("MemoryObservation"))
            }
            (Payload("StateObserved"), "snapshot") => Value(Reference("SnapshotRef")),
            (Payload("StateObserved"), "memories")
            | (Object("MemoryChange"), "before" | "after") => {
                Collection(Object("MemoryObservation"))
            }
            (Payload("Mutation"), "changes") => Collection(Object("MemoryChange")),
            (Object("MemoryChange"), "affected_keys") => Collection(Reference("MemoryKey")),
            (Object("MemoryChange"), "transitions") => Collection(Object("VersionTransition")),
            (Object("MemoryChange"), "derivations") => Collection(Object("MemoryDerivation")),
            (Object("VersionTransition"), "from" | "to")
            | (Object("MemoryDerivation"), "result")
            | (Object("ContextOrigin"), "memory") => Value(Reference("MemoryRef")),
            (Object("MemoryDerivation"), "source") => Value(Object("DerivationSource")),
            (Object("MemoryObservation") | Reference("MemoryRef"), "key") => {
                Value(Reference("MemoryKey"))
            }
            (Object("MemoryObservation"), "version") | (Reference("MemoryRef"), "version_id") => {
                Value(Reference("VersionId"))
            }
            (Reference("MemoryKey"), "native_key") => Value(Object("NativeKey")),
            (Payload("ContextUse"), "invocation_id") => Value(Reference("InvocationId")),
            (Payload("ContextUse"), "mapping_coverage") => Value(Enum("CoverageStatus")),
            (Payload("ContextUse"), "memories") => Collection(Object("ContextMemory")),
            (Object("ContextMemory"), "origins") => Collection(Object("ContextOrigin")),
            (Object("ContextOrigin"), "retrieval") => Value(Reference("RecallRef")),
            (Reference("RecallRef"), "event") => Value(Reference("EventRef")),
            (Payload("TaskStarted"), "config")
            | (Payload("ConfigurationChanged"), "before" | "after") => {
                Value(Reference("ConfigRef"))
            }
            (Payload("TaskResult"), "outcome") => Value(Enum("TaskOutcome")),
            (Payload("TaskStarted"), "input")
            | (Payload("TaskResult"), "output")
            | (Payload("Retrieval"), "query")
            | (Payload("ContextUse"), "request")
            | (Object("ContextMemory"), "injected")
            | (Object("MemoryObservation"), "content") => Value(Captured),
            _ => return None,
        })
    }
}
