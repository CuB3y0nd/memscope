//! Typed reads for the supported local evidence resources.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

use crate::coverage::RecordedCaptureGap;
use crate::evidence::{ContentField, EventRef, JournalPosition, MemoryKey, MemoryRef};
use crate::observation::{NativeRecordTimes, OperationName};

/// Inspect a recorded reference using the caller's authorized Journal scope.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct InspectEvidence {
    /// Exact reference to resolve.
    pub reference: InspectRef,
    /// Optional content selection. An omitted selection returns metadata.
    pub section: Option<InspectSection>,
}

/// Ordering for an observed memory history page.
#[derive(Clone, Copy, Debug, Default, Deserialize, JsonSchema, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MemoryHistoryOrder {
    /// Prefer native commit positions, with an explicitly disclosed receipt fallback.
    #[default]
    Native,
    /// Use Journal receipt positions throughout.
    Receipt,
}

/// Open or continue the observed history of one registered native key.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct MemoryHistoryRequest {
    /// Complete native identity within its registered source.
    pub key: MemoryKey,
    /// Ordering and receipt-fallback policy. Defaults to native-first.
    #[serde(default)]
    pub order: MemoryHistoryOrder,
    /// Requested page size from 1 to 100, defaulting to 20.
    pub limit: Option<u8>,
    /// Previous page's opaque continuation, scoped to all other inputs.
    pub after: Option<String>,
}

/// One observed version in a history page.
#[derive(Serialize)]
pub struct MemoryHistoryVersion {
    /// Registered source that captured the version.
    pub source_id: String,
    /// Immutable observation identifier within the source.
    pub version_id: String,
    /// Native identity selected by the caller.
    pub native_id: String,
    /// Frozen body, or null when unavailable.
    pub text: Option<String>,
    /// Original capture event for this exact version.
    pub captured_by: EventRef,
    /// Native timestamps from the original observation.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub native_times: Option<NativeRecordTimes>,
    /// Verified direct predecessor at this page's Journal cut.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub previous_version_id: Option<String>,
    /// Evidence used to place this row in the selected ordering.
    pub order_basis: MemoryHistoryOrder,
}

/// An actual Operation associated with one observed memory version.
#[derive(Serialize)]
pub struct MemoryHistoryOperation {
    /// Immutable version associated with this operation.
    pub version_id: String,
    /// Actual Operation event resolved within the page's Journal cut.
    pub reference: EventRef,
    /// Operation identity shared by the operation and memory capture.
    pub operation_id: String,
    /// Recorded operation kind.
    pub name: OperationName,
}

/// A fixed-cut page of observed versions for one native key.
#[derive(Serialize)]
pub struct MemoryHistoryPage {
    /// Complete native identity used to scope the query and cursor.
    pub key: MemoryKey,
    /// Ordering selected by the caller.
    pub order: MemoryHistoryOrder,
    /// Database identity that invalidates cursors from another restore generation.
    pub restore_generation: String,
    /// Derived-view revision bound to the same fixed Journal cut.
    pub projection_revision: String,
    /// Inclusive Journal position shared by every continuation.
    pub through: String,
    /// Opaque continuation, or null at the terminal page.
    pub next_cursor: Option<String>,
    /// Versions in the selected deterministic order.
    pub versions: Vec<MemoryHistoryVersion>,
    /// Actual Operation events associated with the returned versions.
    pub operations: Vec<MemoryHistoryOperation>,
    /// Capture gaps visible within the page's source and fixed Journal cut.
    pub gaps: Vec<RecordedCaptureGap>,
    /// More than 32 capture gaps exist within this boundary.
    pub gaps_truncated: bool,
    /// Some versions required receipt-order fallback within this boundary.
    pub native_order_incomplete: bool,
}

/// A typed reference accepted by the local evidence read.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum InspectRef {
    /// A recorded source event.
    Event {
        /// Source and event identity.
        reference: EventRef,
    },
    /// An immutable observed memory version.
    Memory {
        /// Native key and exact captured version.
        reference: MemoryRef,
    },
    /// An immutable check from the authorized public results.
    Check {
        /// Exact previously committed result ID.
        check_id: String,
    },
    /// A task in the local registered Target.
    Run {
        /// Run ID associated with observed evidence.
        run_id: String,
        /// Inclusive Journal boundary for task observations and their links.
        /// Omit to read at the current boundary.
        #[serde(default, deserialize_with = "JournalPosition::deserialize_present")]
        #[schemars(with = "JournalPosition")]
        through: Option<JournalPosition>,
    },
}

/// One supported content selection attached to a verified parent.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum InspectSection {
    /// A retained field chunk resolved through its owning EventRef.
    EventContent {
        /// Recorded event field that owns the content.
        field: ContentField,
        /// Zero-based position of the requested chunk.
        index: u32,
        /// Maximum UTF-8 bytes permitted for this chunk.
        maximum_bytes: u16,
    },
    /// Verified native predecessors and successors of the exact MemoryRef.
    MemoryLineage {
        /// Inclusive Journal cut. Omit to use the current recorded boundary.
        #[serde(default, deserialize_with = "JournalPosition::deserialize_present")]
        #[schemars(with = "JournalPosition")]
        through: Option<JournalPosition>,
        /// Maximum hops in each direction (1 to 8, defaults to 4).
        maximum_hops: Option<u8>,
    },
    /// The beginning of the frozen text for an exact MemoryRef.
    MemoryText {
        /// Maximum UTF-8 bytes permitted for this excerpt.
        maximum_bytes: u16,
    },
}
