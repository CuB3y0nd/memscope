//! Captured evidence shared by the SDK and Journal.

mod authentication;
mod business_time;
mod operation;
mod revision;

pub use authentication::{PrincipalRef, TaskAuthentication};
pub use business_time::{BusinessTime, BusinessTimeBasis, BusinessTimeFields, RequestContext};
pub use operation::{CapturedText, ExtractionInputs, MemoryAction};
pub use operation::{OperationInputs, OperationName, OperationStatus};
pub use revision::{NativeRevision, NativeRevisionScope, NativeWrite, PreviousWrite};

use serde::{Deserialize, Serialize};

use crate::coverage::{CaptureGap, ProducerSequence};
use crate::evidence::{ContentRecord, SnapshotBasis};

/// A bounded batch from a registered observation source.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventBatch {
    /// Observation schema version. The development contract uses 1.
    pub schema_version: u32,
    /// Observations in capture order within this batch.
    pub events: Vec<Observation>,
    /// Declarations for these observations, or chunks in a content-only batch.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub contents: Vec<ContentRecord>,
    /// Delivery reports separate from observations and their receipts.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub gaps: Vec<CaptureGap>,
}

/// A frozen observation, which can be retried with the same identity and payload.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Observation {
    /// Source-local UUID assigned at capture.
    pub event_id: String,
    /// Collector identity, required on live ingest.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub producer_id: Option<String>,
    /// Collector epoch, required on live ingest.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub producer_epoch: Option<String>,
    /// Position in the epoch when the source provides exact sequence evidence.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub sequence: Option<ProducerSequence>,
    /// Native session associated with the operation, when known.
    pub session_id: Option<String>,
    /// Actual task propagated from the Target entry, when observed.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub run_id: Option<String>,
    /// Source-local identity of the observed operation.
    ///
    /// Required on operation, mutation and retrieval observations. A retrieval's operation
    /// ID identifies the actual search. Its event ID identifies the captured evidence.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub operation_id: Option<String>,
    /// Identity evidence from the authenticated task entry, when authorized and available.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub authentication: Option<TaskAuthentication>,
    /// Actual business reference time, when supplied with a traceable basis.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub request_context: Option<RequestContext>,
    /// Evidence captured at the existing operation boundary.
    pub payload: ObservationEvent,
}

/// Evidence supported by the observation wire formats.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ObservationEvent {
    /// Operation evidence captured before confirmed storage changes.
    Operation {
        /// The observed operation's meaning.
        name: OperationName,
        /// The outcome of the observed call.
        status: OperationStatus,
        /// The inputs captured at this operation's boundary.
        inputs: OperationInputs,
        /// The returned candidate evidence, when captured.
        output: CapturedText,
    },
    /// A confirmed native write or deletion.
    Mutation {
        /// Native memory identity in the reporting source.
        native_id: String,
        /// The explicit kind of confirmed change. Never inferred from missing text.
        change: MutationKind,
        /// Required on write admission. Null after body removal or on a deletion.
        text: Option<String>,
        /// Record timestamps reported by the backend at this write, when available.
        #[serde(skip_serializing_if = "Option::is_none")]
        native_times: Option<NativeRecordTimes>,
        /// Native commit evidence from a registered write scope.
        #[serde(skip_serializing_if = "Option::is_none")]
        native_write: Option<NativeWrite>,
        /// Extraction supplying this write, as observed at a qualified native boundary.
        #[serde(skip_serializing_if = "Option::is_none")]
        extraction_event_id: Option<String>,
    },
    /// A record or inventory anchor from an approved native snapshot.
    StateObserved {
        /// Record identity within the native scope. An inventory anchor has none.
        native_id: Option<String>,
        /// Exact authorized snapshot body, unavailable if only structure remains.
        text: Option<String>,
        /// Proof of the bounded snapshot scope and time.
        snapshot: SnapshotBasis,
        /// Ordered event IDs from the same source and snapshot. Empty proves an
        /// empty admitted scope. A positive record has no inventory membership list.
        #[serde(skip_serializing_if = "Option::is_none")]
        members: Option<Vec<String>>,
    },
    /// Results returned by one native search.
    Retrieval {
        /// Query supplied to the native backend.
        query: String,
        /// Hits in their original returned order, including duplicates.
        hits: Vec<RecallHit>,
    },
    /// Input observed at the application's task entry.
    TaskStarted {
        /// Authorized input captured at entry, or its missing-evidence status.
        input: CapturedText,
    },
    /// Context observed in a serialized request sent by a task.
    ContextUse {
        /// Identity assigned at this actual model request boundary.
        invocation_id: String,
        /// Requested model at this invocation. It may be a routing alias and
        /// does not establish which model weights produced the response.
        #[serde(skip_serializing_if = "Option::is_none")]
        model: Option<String>,
        /// Authorized client-visible request.
        request: CapturedText,
        /// Authorized response visible at the client boundary.
        response: CapturedText,
        /// Mapped fragments in the actual submitted request.
        memories: Vec<ContextMemory>,
        /// Local capture coverage of the source mapping.
        mapping_coverage: MappingCoverage,
    },
    /// Outcome and any output observed at the task termination boundary.
    TaskResult {
        /// How the application observed the task end.
        outcome: TaskOutcome,
        /// JSON value captured at the actual business termination, when available.
        output: Option<TaskOutput>,
    },
}

/// Producer-side extent of a request's explicit origin mapping.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MappingCoverage {
    /// The qualified capture boundary declares all memory insertions mapped.
    /// Core still verifies applicable scope, delivery and every source.
    Complete,
    /// Some actual submitted fragments have mapped sources.
    Partial,
    /// The client could not establish mapping coverage.
    Unknown,
}

/// One actual injected fragment and its reported recall sources.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ContextMemory {
    /// Fragment captured from the submitted request.
    pub injected: CapturedText,
    /// Recall slots mapped by the application at context construction.
    pub sources: Vec<RecallSlot>,
}

/// The observed effect of a native mutation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MutationKind {
    /// The backend confirmed a write.
    Write,
    /// The backend confirmed removal of the identified record.
    Delete,
}

/// Observed termination of an application task.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TaskOutcome {
    /// The task ended normally. Correctness is assessed independently.
    Completed,
    /// The task ended with an observed failure.
    Failed,
    /// The task ended after observed cancellation.
    Cancelled,
}

/// Reported times for the native record observed in one write.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NativeRecordTimes {
    /// Native creation time in ISO 8601 format with a UTC offset.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub created_at: Option<String>,
    /// Native last modification time in ISO 8601 format with a UTC offset.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub updated_at: Option<String>,
}

/// The exact recall slot reported as the source of an observed fragment.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecallSlot {
    /// Registered Backend Adapter source that reported the retrieval.
    pub source_id: String,
    /// Source-local retrieval event UUID.
    pub event_id: String,
    /// Zero-based position in the original native response.
    pub position: u8,
    /// Native memory identity observed at that position.
    pub native_id: String,
}

/// Target-owned JSON output captured at the task result boundary.
pub type TaskOutput = serde_json::Value;

/// One actual recall slot with optional exact provenance from the Target.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecallHit {
    /// Native memory identity reported for this slot.
    pub native_id: String,
    /// Frozen text returned by the backend.
    pub text: String,
    /// Evidence from this particular search result, if qualified and unambiguous.
    /// Core resolves the historical write independently at the reader's cut.
    pub native_revision: Option<NativeRevision>,
}
