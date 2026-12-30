//! Evidence from native memory operations.

use serde::{Deserialize, Serialize};

/// An original task input identified by an application-owned native message name.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecentMessageSource {
    /// UTF-8 offset of the user message body in the recent messages.
    pub start: usize,
    /// Registered execution source of the original task.
    pub source_id: String,
    /// Exact original task-start event.
    pub event_id: String,
    /// JSON Pointer to the original message in the captured input.
    pub input_at: String,
}

/// Operation kinds supported by the local Journal.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OperationName {
    /// Extract candidate memories from the inputs submitted to a model.
    Extract,
    /// Native memory call whose outcome is independent of its receipts.
    Memory,
    /// Execute a tool at the Target's original call boundary.
    Tool,
}

/// Outcome observed at the operation boundary.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OperationStatus {
    /// The observed call returned.
    Returned,
    /// The observed call failed.
    Failed,
    /// The observed call was cancelled.
    Cancelled,
}

/// Bounded text captured at an observation boundary.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "status", rename_all = "snake_case", deny_unknown_fields)]
pub enum CapturedText {
    /// The entire declared text fragment was captured.
    Available {
        /// Frozen text, which may be empty.
        text: String,
    },
    /// Only a prefix was available or fit within the capture limit.
    Truncated {
        /// Captured prefix.
        text: String,
    },
    /// Source policy omitted this field.
    NotCaptured,
    /// The integration could not establish the value.
    Unavailable,
}

impl CapturedText {
    /// Returns the stored text, when present.
    #[must_use]
    pub fn text(&self) -> Option<&str> {
        match self {
            Self::Available { text } | Self::Truncated { text } => Some(text),
            Self::NotCaptured | Self::Unavailable => None,
        }
    }
}

/// Captured fragments from the request that extracted candidate memories.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExtractionInputs {
    /// Messages submitted as new input to the native operation.
    pub new_messages: CapturedText,
    /// Prior conversation turns selected by the backend for the actual request.
    pub recent_messages: CapturedText,
    /// Previously stored memories included by the backend in the request.
    pub existing_memories: CapturedText,
    /// Original task references carried by specific native history rows.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub recent_message_sources: Vec<RecentMessageSource>,
    /// Complete submitted model request when the adapter can capture it.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub request: Option<CapturedText>,
}

/// Native action attempted by the backend. The action alone proves no commit.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MemoryAction {
    /// Add one or more items, possibly following extraction.
    Add,
    /// Modify an existing item.
    Update,
    /// Request removal of an existing item.
    Delete,
}

/// Input shapes for evidence captured at the original operation boundary.
#[derive(Debug, Deserialize, Serialize)]
#[serde(untagged, deny_unknown_fields)]
pub enum OperationInputs {
    /// Inputs sent by the memory backend to its extraction model.
    Extraction(ExtractionInputs),
    /// Operation on the backend, without raw exception or argument data.
    Memory {
        /// Native action observed at the call boundary.
        action: MemoryAction,
    },
    /// Actual tool name and arguments selected at the call boundary.
    Tool {
        /// Name of the tool the application called.
        tool_name: String,
        /// Authorized arguments passed to the tool.
        arguments: CapturedText,
    },
}
