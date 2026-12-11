//! Shared contract for literal observed-memory search.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

/// A literal search of authorized text already retained by the Journal.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct MemorySearch {
    /// Literal substring of 1 to 128 Unicode scalar values, excluding NUL.
    pub query: String,
}

/// A retained text match and its exact historical evidence references.
#[derive(Debug, Serialize)]
pub struct MemorySearchHit {
    /// Registered source of the exact version and capture event.
    pub source_id: String,
    /// Immutable historical memory version.
    pub version_id: String,
    /// Native record identity in the registered backend source.
    pub native_id: String,
    /// Original capture event in the registered source.
    pub captured_by: String,
    /// Text retained for the matched version.
    pub text: String,
}

/// A bounded search result in descending Journal receipt order.
#[derive(Debug, Serialize)]
pub struct MemorySearchResults {
    /// Up to 100 matching historical versions.
    pub versions: Vec<MemorySearchHit>,
    /// Whether a further match exists in the searched Journal scope.
    pub truncated: bool,
}
