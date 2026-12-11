//! Shared types for resolved memory evidence.

mod authentication;
mod content;
mod coverage;
mod inspection;
mod native_write;
mod observation;
mod operation;
mod search;
mod snapshot;

pub use authentication::{PrincipalRef, TaskAuthentication};
pub use content::{ContentField, ContentManifest, ContentPart, ContentRecord};
pub use coverage::{
    CaptureCoverage, CaptureCoverageQuery, CaptureCoverageStatus, CaptureGap, CaptureGapReason,
    ProducerSequence, RecordedCaptureGap, RunCaptureCoverage, RunSourceCoverage,
};
pub use inspection::{InspectEvidence, InspectRef, InspectSection};
pub use native_write::{NativeWrite, PreviousWrite};
pub use observation::{
    EventBatch, MutationKind, NativeRecordTimes, Observation, ObservationEvent, RecallHit,
    RecallSlot, TaskOutcome, TaskOutput,
};
pub use operation::{CapturedText, ExtractionInputs, OperationName, OperationStatus};
pub use search::{MemorySearch, MemorySearchHit, MemorySearchResults};
pub use snapshot::{SnapshotArtifact, SnapshotBasis, SnapshotManifest};

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

/// The identity of one observed version of a native memory record.
///
/// Resolve the complete reference to read historical content after later
/// observations of the same record. Version identity is scoped to the native
/// key, registered source, and any known reuse of that key.
#[derive(Clone, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryRef {
    /// Identifies the native record within its registered source.
    pub key: MemoryKey,
    /// Opaque identifier for the observation, independent of native revision and order.
    pub version_id: String,
}

/// A native memory identity scoped to its registered backend source.
#[derive(Clone, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryKey {
    /// Stable identity of the backend source, including isolated copies.
    pub source_id: String,
    /// Identity in the backend's own record model.
    pub native_key: NativeKey,
    /// Distinguishes known reuse of the same native key.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub generation: Option<Generation>,
}

/// A known native record lifecycle, encoded as a canonical decimal string in JSON.
///
/// Canonical strings use unsigned decimal digits with no leading zero except
/// for zero itself. The wire string preserves the full integer range across
/// languages.
#[derive(Clone, Copy, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(try_from = "String", into = "String")]
#[schemars(with = "String")]
pub struct Generation(pub u64);

impl TryFrom<String> for Generation {
    type Error = &'static str;

    fn try_from(value: String) -> Result<Self, Self::Error> {
        let number: u64 = value
            .parse()
            .map_err(|_| "expected an unsigned 64-bit decimal string")?;
        if number.to_string() != value {
            return Err("expected a canonical decimal string");
        }
        Ok(Self(number))
    }
}

impl From<Generation> for String {
    fn from(generation: Generation) -> Self {
        generation.0.to_string()
    }
}

/// A structured backend-native key.
#[derive(Clone, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum NativeKey {
    /// An opaque native identifier.
    Id {
        /// Identifier within the source.
        id: String,
    },
    /// A key inside a structured namespace.
    Namespaced {
        /// Ordered namespace segments.
        namespace: Vec<String>,
        /// Key inside the namespace.
        key: String,
    },
    /// A key composed of multiple identity segments.
    Composite {
        /// Ordered key segments.
        parts: Vec<String>,
    },
}

/// A captured event identified by its source and source-local event ID.
#[derive(Debug, Deserialize, JsonSchema, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventRef {
    /// Registered source that reported the event.
    pub source_id: String,
    /// Stable event identifier within that source.
    pub event_id: String,
}
