//! Scoped evidence from an approved native snapshot.

use serde::{Deserialize, Serialize};

use super::reference::EventRef;

/// A local administrative manifest for verified native readback.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SnapshotManifest {
    /// The development manifest format uses 1.
    pub schema_version: u32,
    /// Registered Backend Adapter source.
    pub source_id: String,
    /// Stable UUID for the observation or complete inventory anchor.
    pub event_id: String,
    /// The approved scope of this readback.
    pub readback: SnapshotReadback,
    /// Scope, capture boundary, and artifact identity for this observation.
    pub snapshot: SnapshotBasis,
}

/// The amount of native state independently read back at one boundary.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SnapshotReadback {
    /// One positive observation, with no inventory coverage claim.
    Record {
        /// Native record identity in the registered scope.
        native_id: String,
        /// Exact authorized record text.
        text: String,
    },
    /// All live records in the declared quiescent scope at a task entry.
    Inventory {
        /// Exact native readback in the order approved by the administrator.
        records: Vec<SnapshotRecord>,
    },
}

/// One member of a complete native readback.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SnapshotRecord {
    /// Stable source-local UUID assigned to the member's immutable observation.
    pub event_id: String,
    /// Native record identity in the registered scope.
    pub native_id: String,
    /// Exact authorized record text.
    pub text: String,
}

/// Evidence for the boundary at which a record was observed.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SnapshotBasis {
    /// Backend-defined scope within the registered source.
    pub native_scope: String,
    /// Verified UUID for this incarnation of the native scope.
    pub scope_lifecycle: String,
    /// Time at which the quiescent baseline was captured, with a UTC offset.
    pub captured_at: String,
    /// Last Journal position at the verified capture boundary, as a decimal string.
    pub through: String,
    /// Last observation at or before the cut. Absent if none has committed.
    pub through_event: Option<EventRef>,
    /// Files required by the qualified adapter to verify this observation.
    pub artifacts: Vec<SnapshotArtifact>,
}

/// The content identity of a file in the approved snapshot bundle.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SnapshotArtifact {
    /// Filename within the local snapshot bundle.
    pub name: String,
    /// Exact number of bytes, as a canonical decimal string.
    pub byte_length: String,
    /// Lowercase SHA-256 digest of the file.
    pub sha256: String,
}
