//! Native revision evidence within a registered storage lifecycle.

use serde::{Deserialize, Serialize};

/// Storage incarnation qualified by a deployment, independent of process restarts.
///
/// One registration covers a single native scope. Admitting evidence from a
/// search additionally requires qualification of the returned point revisions.
#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NativeRevisionScope {
    /// Name of the storage scope to which the actual client must be bound.
    pub native_scope: String,
    /// Deployment-assigned UUID, renewed whenever the native scope is recreated.
    pub scope_lifecycle: String,
}

impl NativeRevisionScope {
    /// Validate the registration shape. Only the deployment can establish
    /// isolation and the meaning of positions inside this incarnation.
    #[must_use]
    pub fn valid(&self) -> bool {
        (1..=128).contains(&self.native_scope.len())
            && !self.native_scope.contains('\0')
            && uuid::Uuid::parse_str(&self.scope_lifecycle)
                .is_ok_and(|id| id.to_string() == self.scope_lifecycle)
    }
}

/// Native point revision returned by the original search operation.
///
/// Equality with a completed write position is meaningful only for the same
/// record in a scope qualified for that comparison. This supplies no evidence
/// of the order of search or of the record's current contents.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NativeRevision {
    /// Qualified storage scope of the native response.
    pub native_scope: String,
    /// Exact registered incarnation at the search boundary.
    pub scope_lifecycle: String,
    /// Returned revision as a canonical unsigned decimal string.
    pub position: String,
}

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
    /// Opaque user partition observed on a qualified single-record write.
    /// Equality is scoped to this storage incarnation and conveys no authority.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub user_scope: Option<String>,
    /// True for an observed update and false for an observed add. Absent if unknown.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub update: Option<bool>,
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
