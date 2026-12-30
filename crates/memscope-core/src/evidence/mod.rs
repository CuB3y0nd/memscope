//! Recorded events, retained content and scoped evidence queries.

pub(crate) mod business_time;
pub(super) mod content;
pub(crate) mod cursors;
mod events;
pub(crate) mod extraction;
mod inspection;
mod runs;
mod tasks;
mod uses;

pub use content::{ContentChunk, ContentStatus, ContentSummary};
pub use events::{
    DeletionHistory, EventFilter, EventPage, JournalEvent, OperationWrites, VersionPreview,
};
pub use inspection::{EvidenceDetail, EvidenceMatches};
pub use runs::{RecordedRecall, RecordedRecallHit, RunRecalls};
pub use runs::{RunContext, RunEvidence, RunResult, RunStart, VerifiedRecall};
pub use runs::{RunContextMemory, RunToolCall};
pub use tasks::{TaskEntry, TaskList};
pub use uses::{MemoryUse, MemoryUsePage};

/// Byte limit for captured memory text and encoded task output.
pub(crate) const MAX_CAPTURED_CONTENT_BYTES: usize = 8192;

/// Check a canonical source-local UUID before using it as an evidence reference.
pub(crate) fn valid_event_id(value: &str) -> bool {
    uuid::Uuid::parse_str(value).is_ok_and(|parsed| parsed.to_string() == value)
}
