//! Native write evidence within a registered storage lifecycle.

use serde::{Deserialize, Serialize};

/// A confirmed write from a registered scope with comparable native positions.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NativeWrite {
    /// Backend-defined scope approved for the source.
    pub native_scope: String,
    /// UUID identifying this incarnation of the native scope.
    pub scope_lifecycle: String,
    /// Completed native write position as a canonical unsigned decimal string.
    pub position: String,
    /// Observed predecessor, when the qualified adapter can identify it.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub previous: Option<PreviousWrite>,
}

/// The observed pre-state and the source-local write that captured that version.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PreviousWrite {
    /// Source-local event ID of the already observed version.
    pub event_id: String,
    /// Native position observed at the predecessor's commit.
    pub position: String,
    /// Exact text returned by the update's original pre-state read.
    pub text: String,
}
