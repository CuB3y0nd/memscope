//! Shared types for resolved memory evidence.

mod authentication;
mod content;
mod native_write;
mod observation;
mod operation;
mod search;
mod snapshot;
mod trace;

pub use authentication::{PrincipalRef, TaskAuthentication};
pub use content::{ContentField, ContentManifest, ContentPart, ContentRecord};
pub use native_write::{NativeWrite, PreviousWrite};
pub use observation::{
    EventBatch, MutationKind, NativeRecordTimes, Observation, ObservationEvent, RecallHit,
    RecallSlot, TaskOutcome, TaskOutput,
};
pub use operation::{CapturedText, ExtractionInputs, OperationName, OperationStatus};
pub use search::{MemorySearch, MemorySearchHit, MemorySearchResults};
pub use snapshot::{SnapshotArtifact, SnapshotBasis, SnapshotManifest};
pub use trace::{MemorySourceTrace, TraceEvent, TraceRecall, TraceStop, TraceVersion};

use serde::{Deserialize, Serialize};

/// The identity of one observed version of a native memory record.
///
/// Resolve the complete reference to read historical content after later
/// observations of the same record. Version identity is scoped to the native
/// key, registered source, and any known reuse of that key.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryRef {
    /// Identifies the native record within its registered source.
    pub key: MemoryKey,
    /// Opaque identifier for the observation, independent of native revision and order.
    pub version_id: String,
}

/// A native memory identity scoped to its registered backend source.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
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
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(try_from = "String", into = "String")]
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
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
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
#[derive(Debug, Deserialize, Serialize)]
pub struct EventRef {
    /// Registered source that reported the event.
    pub source_id: String,
    /// Stable event identifier within that source.
    pub event_id: String,
}

/// The content observed for one memory version and the event that captured it.
#[derive(Debug, Deserialize, Serialize)]
pub struct MemoryVersion {
    /// Immutable reference that identifies this observation.
    pub reference: MemoryRef,
    /// Content state at the observation boundary.
    pub content: CapturedContent,
    /// Record times from the native evidence available at capture.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub native_times: Option<NativeRecordTimes>,
    /// Reference to the event at which the version was captured.
    pub captured_by: EventRef,
}

/// The capture state of a version's content.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum CapturedContent {
    /// The full captured value is available.
    Available {
        /// Immutable reference to the captured content.
        content_ref: String,
    },
    /// The captured value was redacted.
    Redacted {
        /// Reference to the redacted copy, when retained.
        #[serde(skip_serializing_if = "Option::is_none")]
        content_ref: Option<String>,
    },
    /// Only a bounded fragment was captured.
    Truncated {
        /// Reference to the fragment.
        content_ref: String,
    },
    /// Capture omitted this content.
    NotCaptured,
    /// The source could not provide the content at the capture boundary.
    Unavailable,
}

impl CapturedContent {
    /// Returns the immutable content reference when a value or fragment is available.
    pub fn content_ref(&self) -> Option<&str> {
        match self {
            Self::Available { content_ref } | Self::Truncated { content_ref } => Some(content_ref),
            Self::Redacted { content_ref } => content_ref.as_deref(),
            Self::NotCaptured | Self::Unavailable => None,
        }
    }
}
