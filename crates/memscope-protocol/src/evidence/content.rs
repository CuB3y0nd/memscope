//! Envelopes for content carried separately from an observation.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

/// The existing observation field whose captured bytes are carried separately.
#[derive(
    Clone, Copy, Debug, Deserialize, Eq, Hash, JsonSchema, Ord, PartialEq, PartialOrd, Serialize,
)]
#[serde(rename_all = "snake_case")]
pub enum ContentField {
    /// JSON serialization of the structured task output.
    TaskOutput,
    /// The observed result of a returned application tool operation.
    ToolOutput,
    /// The captured request at the model client boundary.
    ModelRequest,
    /// The captured response at the model client boundary.
    ModelResponse,
    /// Newly submitted messages in a memory extraction request.
    ExtractionNewMessages,
    /// Earlier messages in the actual extraction request.
    ExtractionRecentMessages,
    /// Prior memory in the actual extraction request.
    ExtractionExistingMemories,
    /// Captured response to the memory extraction request.
    ExtractionResponse,
}

impl ContentField {
    /// Returns the canonical field name used in routes and ownership indexes.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::TaskOutput => "task_output",
            Self::ToolOutput => "tool_output",
            Self::ModelRequest => "model_request",
            Self::ModelResponse => "model_response",
            Self::ExtractionNewMessages => "extraction_new_messages",
            Self::ExtractionRecentMessages => "extraction_recent_messages",
            Self::ExtractionExistingMemories => "extraction_existing_memories",
            Self::ExtractionResponse => "extraction_response",
        }
    }
}

/// A content declaration attached atomically to its owning observation.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ContentManifest {
    /// Source-local identity of the event that owns this field.
    pub event_id: String,
    /// Field whose inline value was omitted to carry its bytes in chunks.
    pub field: ContentField,
    /// Number of captured UTF-8 bytes as a canonical unsigned decimal string.
    pub byte_length: String,
    /// Number of chunks that represent the captured bytes.
    pub chunks: u32,
    /// Lowercase hexadecimal SHA-256 of the captured bytes in order.
    pub sha256: String,
    /// Whether the captured bytes represent the complete source field.
    #[serde(default = "complete_by_default", skip_serializing_if = "is_complete")]
    pub complete: bool,
}

/// A bounded piece of the text frozen at the original observation boundary.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ContentPart {
    /// Source-local owner of the content field.
    pub event_id: String,
    /// Field declared by the owner's manifest.
    pub field: ContentField,
    /// Zero-based index in the original captured bytes.
    pub index: u32,
    /// Exact UTF-8 text for this index.
    pub text: String,
}

/// A content declaration or chunk sent through the existing observation grant.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum ContentRecord {
    /// Declares content owned by an observation in the same batch.
    Manifest(ContentManifest),
    /// Carries a chunk for content previously declared by the same source.
    Chunk(ContentPart),
}

/// Unspecified completeness describes a complete capture at the source.
const fn complete_by_default() -> bool {
    true
}

/// The default may be omitted to keep independently retried manifests compact.
const fn is_complete(complete: &bool) -> bool {
    *complete
}
