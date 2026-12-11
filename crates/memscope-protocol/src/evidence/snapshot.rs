//! Scoped evidence from an approved native snapshot.

use serde::{Deserialize, Serialize};

use super::reference::EventRef;

/// A local import manifest for one positively observed record.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SnapshotManifest {
    /// The development manifest format uses 1.
    pub schema_version: u32,
    /// Registered Backend Adapter source.
    pub source_id: String,
    /// Stable UUID for this record observation.
    pub event_id: String,
    /// Native record listed in the approved snapshot readback.
    pub native_id: String,
    /// Exact record text in the snapshot readback.
    pub text: String,
    /// Scope, capture boundary, and artifact identity for this observation.
    pub snapshot: SnapshotBasis,
}

/// Evidence for the boundary at which a record was observed.
#[derive(Debug, Deserialize, Serialize)]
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
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SnapshotArtifact {
    /// Filename within the local snapshot bundle.
    pub name: String,
    /// Exact number of bytes, as a canonical decimal string.
    pub byte_length: String,
    /// Lowercase SHA-256 digest of the file.
    pub sha256: String,
}
