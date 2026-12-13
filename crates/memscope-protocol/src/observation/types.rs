//! Fixed, read-only Memory IR views for static field and enum resolution.
//!
//! These describe resolved observations. Each source can supply only the
//! evidence its capture and resolution contracts support. Recognizing a field
//! grants no access to a value or assurance that it was captured.

use super::TaskOutcome;
use ObservationField::{Collection, Value};

/// Revision of the static domain types, independent of the event wire schema.
/// Keep the initial revision through the first release. After release,
/// increment for changes to event names, field types, or enum members.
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
    pub const fn member_name(self) -> &'static str {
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

/// Declare each structured field type once for both lookup and reserved names.
macro_rules! named_fields {
    ($($constant:ident => $kind:ident($name:literal)),+ $(,)?) => {
        impl ObservationType {
            /// Names reserved by the fixed field registry.
            const NAMED_FIELDS: &'static [&'static str] = &[$($name),+];
            $(
                #[doc = concat!("The registered `", $name, "` field type.")]
                pub const $constant: Self = Self::$kind($name);
            )+
        }
    };
}

named_fields! {
    ACTOR_ATTRIBUTION => Object("ActorAttribution"),
    BACKEND_CURSOR => Object("BackendCursor"),
    BUSINESS_TIME => Object("BusinessTime"),
    CONTEXT_MEMORY => Object("ContextMemory"),
    CONTEXT_ORIGIN => Object("ContextOrigin"),
    DERIVATION_SOURCE => Object("DerivationSource"),
    MEMORY_CHANGE => Object("MemoryChange"),
    MEMORY_DERIVATION => Object("MemoryDerivation"),
    MEMORY_OBSERVATION => Object("MemoryObservation"),
    NATIVE_KEY => Object("NativeKey"),
    RECALL_HIT => Object("RecallHit"),
    REQUEST_CONTEXT => Object("RequestContext"),
    VERSION_TRANSITION => Object("VersionTransition"),
    CONFIG_REF => Reference("ConfigRef"),
    EVENT_ID => Reference("EventId"),
    EVENT_REF => Reference("EventRef"),
    EVIDENCE_REF => Reference("EvidenceRef"),
    INVOCATION_ID => Reference("InvocationId"),
    MEMORY_KEY => Reference("MemoryKey"),
    MEMORY_REF => Reference("MemoryRef"),
    OPERATION_ID => Reference("OperationId"),
    PRINCIPAL_REF => Reference("PrincipalRef"),
    PRODUCER_EPOCH => Reference("ProducerEpoch"),
    PRODUCER_ID => Reference("ProducerId"),
    RECALL_REF => Reference("RecallRef"),
    RUN_ID => Reference("RunId"),
    SESSION_ID => Reference("SessionId"),
    SNAPSHOT_REF => Reference("SnapshotRef"),
    SOURCE_ID => Reference("SourceId"),
    VERSION_ID => Reference("VersionId"),
}

impl ObservationType {
    /// Return whether a name already denotes a fixed domain type.
    #[must_use]
    pub fn is_name(name: &str) -> bool {
        Self::NAMED_FIELDS.contains(&name)
            || OBSERVATION_EVENT_KINDS.contains(&name)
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
                    | "MemoryVersion"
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
            Bool, Captured, ContentRef, Enum, Event, Float, Payload, Text, Timestamp, UInt,
        };

        if let Event(kind) = self
            && !OBSERVATION_EVENT_KINDS.contains(&kind)
        {
            return None;
        }
        Some(match (self, name) {
            (Event(kind), "payload") => Value(Payload(kind)),
            (Event(_), "schema_version" | "sequence")
            | (Self::MEMORY_KEY, "generation")
            | (Self::CONTEXT_MEMORY, "message_index")
            | (Self::RECALL_REF, "hit_index") => Value(UInt),
            (Event(_), "occurred_at" | "observed_at") | (Self::BUSINESS_TIME, "instant") => {
                Value(Timestamp)
            }
            (Event(_), "event_id") | (Self::EVENT_REF, "event_id") => Value(Self::EVENT_ID),
            (Event(_), "source_id") | (Self::EVENT_REF | Self::MEMORY_KEY, "source_id") => {
                Value(Self::SOURCE_ID)
            }
            (Event(_), "producer_id") => Value(Self::PRODUCER_ID),
            (Event(_), "producer_epoch") => Value(Self::PRODUCER_EPOCH),
            (Event(_), "operation_id") => Value(Self::OPERATION_ID),
            (Event(_), "run_id") => Value(Self::RUN_ID),
            (Event(_), "session_id") => Value(Self::SESSION_ID),
            (Event(_), "backend_position") => Value(Self::BACKEND_CURSOR),
            (Event(_), "request_context") => Value(Self::REQUEST_CONTEXT),
            (Self::REQUEST_CONTEXT, "principal") | (Self::ACTOR_ATTRIBUTION, "actor") => {
                Value(Self::PRINCIPAL_REF)
            }
            (Self::REQUEST_CONTEXT, "business_time") => Value(Self::BUSINESS_TIME),
            (Self::REQUEST_CONTEXT, "authentication_evidence") | (Self::BUSINESS_TIME, "basis") => {
                Value(Self::EVIDENCE_REF)
            }
            (Self::REQUEST_CONTEXT, "attribution") => Collection(Self::ACTOR_ATTRIBUTION),
            (Self::ACTOR_ATTRIBUTION, "role") => Value(Enum("ActorRole")),
            (Self::ACTOR_ATTRIBUTION, "basis") => Value(Enum("IdentityBasis")),
            (Self::ACTOR_ATTRIBUTION, "evidence")
            | (Payload("Operation"), "inputs" | "outputs")
            | (Payload("TaskResult"), "business_evidence") => Collection(Self::EVIDENCE_REF),
            (Self::BUSINESS_TIME, "date" | "timezone")
            | (Self::PRINCIPAL_REF, "issuer" | "subject")
            | (Payload("Operation"), "name") => Value(Text),
            (Payload("Operation"), "status") => Value(Enum("OperationStatus")),
            (Payload("Retrieval"), "hits") => Collection(Self::RECALL_HIT),
            (Payload("Retrieval"), "ranked") => Value(Bool),
            (Payload("Retrieval"), "filter")
            | (Payload("RecallState"), "state")
            | (Self::MEMORY_OBSERVATION, "native_metadata") => Value(ContentRef),
            (Self::RECALL_HIT, "score") => Value(Float),
            (Self::RECALL_HIT | Payload("RecallState"), "memory") => {
                Value(Self::MEMORY_OBSERVATION)
            }
            (Payload("StateObserved"), "snapshot") => Value(Self::SNAPSHOT_REF),
            (Payload("StateObserved"), "memories") | (Self::MEMORY_CHANGE, "before" | "after") => {
                Collection(Self::MEMORY_OBSERVATION)
            }
            (Payload("Mutation"), "changes") => Collection(Self::MEMORY_CHANGE),
            (Self::MEMORY_CHANGE, "affected_keys") => Collection(Self::MEMORY_KEY),
            (Self::MEMORY_CHANGE, "transitions") => Collection(Self::VERSION_TRANSITION),
            (Self::MEMORY_CHANGE, "derivations") => Collection(Self::MEMORY_DERIVATION),
            (Self::VERSION_TRANSITION, "from" | "to")
            | (Self::MEMORY_DERIVATION, "result")
            | (Self::CONTEXT_ORIGIN, "memory") => Value(Self::MEMORY_REF),
            (Self::MEMORY_DERIVATION, "source") => Value(Self::DERIVATION_SOURCE),
            (Self::MEMORY_OBSERVATION | Self::MEMORY_REF, "key") => Value(Self::MEMORY_KEY),
            (Self::MEMORY_OBSERVATION, "version") | (Self::MEMORY_REF, "version_id") => {
                Value(Self::VERSION_ID)
            }
            (Self::MEMORY_KEY, "native_key") => Value(Self::NATIVE_KEY),
            (Payload("ContextUse"), "invocation_id") => Value(Self::INVOCATION_ID),
            (Payload("ContextUse"), "mapping_coverage") => Value(Enum("CoverageStatus")),
            (Payload("ContextUse"), "memories") => Collection(Self::CONTEXT_MEMORY),
            (Self::CONTEXT_MEMORY, "origins") => Collection(Self::CONTEXT_ORIGIN),
            (Self::CONTEXT_ORIGIN, "retrieval") => Value(Self::RECALL_REF),
            (Self::RECALL_REF, "event") => Value(Self::EVENT_REF),
            (Payload("TaskStarted"), "config")
            | (Payload("ConfigurationChanged"), "before" | "after") => Value(Self::CONFIG_REF),
            (Payload("TaskResult"), "outcome") => Value(Enum("TaskOutcome")),
            (Payload("TaskStarted"), "input")
            | (Payload("TaskResult"), "output")
            | (Payload("Retrieval"), "query")
            | (Payload("ContextUse"), "request")
            | (Self::CONTEXT_MEMORY, "injected")
            | (Self::MEMORY_OBSERVATION, "content") => Value(Captured),
            _ => return None,
        })
    }
}
