//! Authorized operations on the local observation Journal.

pub mod analyst;
pub mod experiments;

mod checks;
mod evidence;
mod findings;
mod journal;
mod memory;

pub use checks::{
    CheckAccess, CheckActor, CheckCredential, PendingCheck, RuleAdministration, RuleApproval,
    RuleError, VerifiedCheck, VerifiedDecision,
};
pub use memscope_spec::MAX_SOURCE_BYTES as MAX_RULE_SOURCE_BYTES;

pub use evidence::{ContentChunk, ContentStatus, ContentSummary};
pub use evidence::{DeletionHistory, EventPage, JournalEvent, OperationWrites, VersionPreview};
pub use evidence::{EvidenceDetail, EvidenceMatches, MemoryUse, MemoryUsePage};
pub use evidence::{RecordedRecall, RecordedRecallHit, RunRecalls};
pub use evidence::{RunContext, RunEvidence, RunResult, RunStart, VerifiedRecall};
pub use evidence::{RunContextMemory, RunToolCall};
pub use journal::{AuthenticationAuthority, CaptureSource, CaptureSources};
pub use journal::{BackendObservation, BackendProfile, RegisteredSources};
pub use journal::{CaptureCompletion, CaptureReconciliation};
pub use journal::{Error, Receipt};
pub use memory::{HeadUncertainty, ObservedHead, ObservedVersion, VerifiedSnapshot};
pub use memory::{NativeWriteScope, SnapshotError, import_snapshot};

use std::sync::Arc;

use sqlx::PgPool;

/// The local Journal scoped to one Target and execution environment.
#[derive(Clone)]
pub struct Journal {
    /// Shared pool for the Target's event log and read indexes.
    pool: PgPool,
    /// Registered grants for the Backend Adapter and Execution Hook.
    sources: Arc<CaptureSources>,
    /// Credential required by the read interface.
    read_token: String,
    /// Independent local roles for check operations. Capture has separate grants.
    check_access: CheckAccess,
    /// Per-instance key that authenticates continuation tokens.
    cursor_key: [u8; 32],
}
