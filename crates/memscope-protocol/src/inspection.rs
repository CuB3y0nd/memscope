//! Typed reads for the supported local evidence resources.

use schemars::JsonSchema;
use serde::Deserialize;

use crate::evidence::{ContentField, EventRef, JournalPosition, MemoryRef};

/// Inspect a recorded reference using the caller's authorized Journal scope.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct InspectEvidence {
    /// Exact reference to resolve.
    pub reference: InspectRef,
    /// Optional content selection. An omitted selection returns metadata.
    pub section: Option<InspectSection>,
}

/// Page the recorded model-request uses of one exact observed memory version.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct ListMemoryUses {
    /// Complete native identity and immutable version to inspect.
    pub reference: MemoryRef,
    /// Requested page size. Core defaults to 20 and accepts 1 through 100.
    pub limit: Option<u8>,
    /// Opaque continuation returned by the preceding page.
    pub after: Option<String>,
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
