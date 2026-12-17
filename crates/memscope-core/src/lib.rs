//! Authorized operations on the local observation Journal.

pub mod analyst;
pub mod experiments;
pub mod repairs;

mod checks;
mod evidence;
mod findings;
mod journal;
mod memory;

pub use checks::{
    PendingCheck, RuleAdministration, RuleApproval, RuleError, VerifiedCheck, VerifiedDecision,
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
pub use journal::{Journal, SdkRegistration};
pub use memory::{HeadUncertainty, ObservedHead, ObservedVersion, VerifiedSnapshot};
pub use memory::{NativeWriteScope, SnapshotError, import_snapshot};
