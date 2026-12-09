//! Shared read contract for the recorded sources of a model request.

use serde::{Deserialize, Serialize};

use crate::NativeRecordTimes;

/// The recorded provenance of one memory fragment submitted to a model.
///
/// Each link ends at its own observation boundary. Missing links are reported
/// without inferring a version from current state or a cause from text.
#[derive(Debug, Deserialize, Serialize)]
pub struct MemorySourceTrace {
    /// Exact model request context selected by the caller.
    pub context: TraceEvent,
    /// Original native recall position verified for this context, when known.
    pub recall: Option<TraceRecall>,
    /// Immutable historical version verified for that exact recall position.
    pub version: Option<TraceVersion>,
    /// Exact native write observation that recorded the verified version.
    pub write: Option<TraceEvent>,
    /// Extraction observed for the same native write operation and session.
    pub extraction: Option<TraceEvent>,
    /// Boundary that prevented a further verified link, if any.
    pub stop: Option<TraceStop>,
}

/// An immutable event reference and its Journal receipt time.
#[derive(Debug, Deserialize, Serialize)]
pub struct TraceEvent {
    /// Registered source that reported or imported the event.
    pub source_id: String,
    /// Immutable event identity within the source.
    pub event_id: String,
    /// Journal server receipt time in UTC. Native operation times are separate.
    pub received_at: String,
}

/// The original position verified for this fragment in a native recall.
#[derive(Debug, Deserialize, Serialize)]
pub struct TraceRecall {
    /// Event containing the original ordered recall results.
    pub event: TraceEvent,
    /// Zero-based position in the native response, including repeated hits.
    pub position: i32,
}

/// The frozen version returned by the verified recall position.
#[derive(Debug, Deserialize, Serialize)]
pub struct TraceVersion {
    /// Journal-assigned version identity in the source of the write event.
    pub version_id: String,
    /// Original text recorded by the write event.
    pub text: String,
    /// Creation or modification times reported by the backend for this version.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub native_times: Option<NativeRecordTimes>,
}

/// Why the Journal could not continue following the evidence.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TraceStop {
    /// The context lacks a verified link to an exact recall result position.
    RecallUnverified,
    /// The recall exists, but the Journal cannot verify the historical version.
    VersionUnverified,
    /// No extraction event is verified for the original write operation.
    ExtractionUnavailable,
}
