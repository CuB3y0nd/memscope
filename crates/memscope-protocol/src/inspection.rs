//! Typed reads for the supported local evidence resources.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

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

/// Compare two exact observed versions at one explicit Journal boundary.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct MemoryDiffRequest {
    /// Exact version used as the left side of the comparison.
    pub reference: MemoryRef,
    /// Exact version used as the right side of the comparison.
    pub against: MemoryRef,
    /// Inclusive Journal position bounding both observations.
    pub through: JournalPosition,
    /// Maximum UTF-8 bytes returned for each side of the text comparison.
    pub maximum_bytes: u16,
}

/// One ordered, bounded comparison of two immutable observations.
///
/// The caller selects both sides. Their order does not establish native
/// chronology, a direct Version Transition, or the record's current state.
#[derive(Serialize)]
pub struct VersionDiff {
    /// Exact left-side reference and its original capture.
    pub before: ComparedVersion,
    /// Exact right-side reference and its original capture.
    pub after: ComparedVersion,
    /// Inclusive Journal position bounding both observations.
    pub through: String,
    /// Line-oriented comparison of the two retained bodies.
    pub text: TextDiff,
    /// Native record timestamps, including unavailable values.
    pub native_times: NativeTimesDiff,
}

/// One exact side of a version comparison.
#[derive(Serialize)]
pub struct ComparedVersion {
    /// Full native key and immutable version supplied by the caller.
    pub reference: MemoryRef,
    /// Event that originally captured this exact version.
    pub captured_by: EventRef,
    /// Availability of the retained body in this bounded result.
    pub body: ComparedBody,
}

/// Body coverage for one side of a bounded comparison.
#[derive(Serialize)]
pub struct ComparedBody {
    /// Whether the complete body, a bounded prefix, or no body is available.
    pub status: BodyStatus,
    /// Retained UTF-8 length as decimal text, or null when unavailable.
    pub byte_length: Option<String>,
}

/// Availability of one observed memory body in a comparison.
#[derive(Clone, Copy, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BodyStatus {
    /// The complete retained body participates in the returned comparison.
    Complete,
    /// The retained body exists but its returned text is bounded.
    Partial,
    /// No retained body is available for comparison.
    Unavailable,
}

/// A deterministic, line-oriented difference between two captured strings.
#[derive(Debug, Eq, PartialEq, Serialize)]
pub struct TextDiff {
    /// Whether the complete retained strings differ, or null when a body is unavailable.
    pub changed: Option<bool>,
    /// Ordered unchanged, removed, and added text segments within the byte budgets.
    pub segments: Vec<TextDiffSegment>,
}

/// One run of text with the same comparison status.
#[derive(Debug, Eq, PartialEq, Serialize)]
pub struct TextDiffSegment {
    /// Whether this text occurs on both sides or only on one side.
    pub status: TextDiffStatus,
    /// Exact retained text, including its original line endings.
    pub text: String,
}

/// The side on which a text segment occurs.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TextDiffStatus {
    /// The text occurs at the corresponding position on both sides.
    Unchanged,
    /// The text occurs only in the before version.
    Removed,
    /// The text occurs only in the after version.
    Added,
}

/// Differences in backend-reported creation and modification timestamps.
#[derive(Serialize)]
pub struct NativeTimesDiff {
    /// Native record creation time on each side.
    pub created_at: AttributeDiff,
    /// Native record modification time on each side.
    pub updated_at: AttributeDiff,
}

/// Two captured values for one native attribute.
#[derive(Serialize)]
pub struct AttributeDiff {
    /// Value captured for the before version, or null when unavailable.
    pub before: Option<String>,
    /// Value captured for the after version, or null when unavailable.
    pub after: Option<String>,
    /// Whether both available values differ, or null when either value is unavailable.
    pub changed: Option<bool>,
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
    /// A bounded comparison with another exact MemoryRef at an explicit cut.
    MemoryDiff {
        /// Exact version used as the right side of the comparison.
        against: MemoryRef,
        /// Inclusive Journal position bounding both observations.
        through: JournalPosition,
        /// Maximum UTF-8 bytes returned for each side of the text comparison.
        maximum_bytes: u16,
    },
}
