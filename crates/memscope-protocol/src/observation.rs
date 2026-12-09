//! Captured evidence shared by the SDK and Journal.

use serde::{Deserialize, Serialize};

use crate::{
    CapturedText, ContentRecord, ExtractionInputs, NativeWrite, OperationName, OperationStatus,
    SnapshotBasis, TaskAuthentication,
};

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
}

/// A frozen observation, which can be retried with the same identity and payload.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Observation {
    /// Source-local UUID assigned at capture.
    pub event_id: String,
    /// Native session associated with the operation, when known.
    pub session_id: Option<String>,
    /// Source-local identity of the observed native operation, when established.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub operation_id: Option<String>,
    /// Identity evidence from the authenticated task entry, when authorized and available.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub authentication: Option<TaskAuthentication>,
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
        /// The actual inputs by their role in extraction.
        inputs: ExtractionInputs,
        /// The returned candidate evidence, when captured.
        output: CapturedText,
    },
    /// A confirmed native write or deletion.
    Mutation {
        /// Native memory identity in the reporting source.
        native_id: String,
        /// The kind of confirmed change. Existing writes use the default.
        #[serde(default, skip_serializing_if = "MutationKind::is_write")]
        change: MutationKind,
        /// Frozen text when the operation confirmed a write.
        #[serde(skip_serializing_if = "Option::is_none")]
        text: Option<String>,
        /// Record timestamps reported by the backend at this write, when available.
        #[serde(skip_serializing_if = "Option::is_none")]
        native_times: Option<NativeRecordTimes>,
        /// Native commit evidence from a registered write scope.
        #[serde(skip_serializing_if = "Option::is_none")]
        native_write: Option<NativeWrite>,
    },
    /// A positive state observation from an approved native snapshot.
    StateObserved {
        /// Record identity within the snapshot's native scope lifecycle.
        native_id: String,
        /// Exact state read from the authorized snapshot.
        text: String,
        /// Proof of the bounded snapshot scope and time.
        snapshot: SnapshotBasis,
    },
    /// Results returned by one native search.
    Retrieval {
        /// The task propagated from its execution boundary, when known.
        #[serde(skip_serializing_if = "Option::is_none")]
        run_id: Option<String>,
        /// Query supplied to the native backend.
        query: String,
        /// Hits in their original returned order, including duplicates.
        hits: Vec<RecallHit>,
    },
    /// A producer reports observations it could not deliver.
    CaptureGap {
        /// Count of observations lost by the producer.
        dropped: u32,
    },
    /// Input observed at the application's task entry.
    TaskStarted {
        /// Task identity within the Target execution scope.
        run_id: String,
        /// Authorized input captured at entry, or its missing-evidence status.
        input: CapturedText,
    },
    /// Context observed in a serialized request sent by a task.
    ContextUse {
        /// Task identity within the Target execution scope.
        run_id: String,
        /// Exact context observed at the model client, when captured.
        fragment: Option<String>,
        /// Recall slot reported by the producer, pending Journal verification.
        retrieval: Option<RecallSlot>,
    },
    /// Outcome and any output observed at the task termination boundary.
    TaskResult {
        /// Task identity within the Target execution scope.
        run_id: String,
        /// How the application observed the task end.
        outcome: TaskOutcome,
        /// Model identifier, when observed at the result boundary.
        model: Option<String>,
        /// Structured output captured at that boundary, if available.
        output: Option<TaskOutput>,
    },
}

/// The observed effect of a native mutation.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MutationKind {
    /// The backend confirmed a write.
    #[default]
    Write,
    /// The backend confirmed removal of the identified record.
    Delete,
}

impl MutationKind {
    /// Omit the default mutation kind on the wire so existing write fixtures remain valid.
    fn is_write(&self) -> bool {
        *self == Self::Write
    }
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

impl ObservationEvent {
    /// Returns the task linked to an execution observation.
    #[must_use]
    pub fn execution_run_id(&self) -> Option<&str> {
        match self {
            Self::TaskStarted { run_id, .. }
            | Self::ContextUse { run_id, .. }
            | Self::TaskResult { run_id, .. } => Some(run_id),
            _ => None,
        }
    }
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

/// Target-owned structured output captured at the task result boundary.
pub type TaskOutput = serde_json::Map<String, serde_json::Value>;

/// One actual recall slot with optional exact provenance from the Target.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecallHit {
    /// Native memory identity reported for this slot.
    pub native_id: String,
    /// Frozen text returned by the backend.
    pub text: String,
    /// Source-local confirmed write that the Target associated with this hit, if known.
    pub mutation_event_id: Option<String>,
}
