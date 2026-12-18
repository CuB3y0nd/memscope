//! Transport-neutral read model for Findings backed by independent checks.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

use crate::check::CheckRef;
use crate::evidence::{EventRef, JournalPosition};

/// Exact request to read a public Finding under the caller's current grant.
#[derive(Clone, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingRef {
    /// Stable Finding identity.
    pub id: String,
    /// Positive canonical decimal revision. The reader must supply the exact revision.
    pub revision: String,
}

/// One immutable Finding revision backed by a confirmed independent violation.
/// Open the exact CheckResult for its requirements, inputs, and evidence gaps.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Finding {
    /// Stable identity for the check and actual subject.
    pub id: String,
    /// Exact positive decimal revision of the recorded violation.
    pub revision: String,
    /// Independently evaluated check that supports the Finding.
    pub check_id: String,
    /// Exact approved binding.
    pub check: CheckRef,
    /// Name of its approved declaration.
    pub check_name: String,
    /// Kind of evidence evaluated by the approved check.
    pub subject_kind: String,
    /// At least one comparison is currently published for this exact revision.
    pub has_comparison: bool,
    /// Actual source-local subject of the check.
    pub subject: EventRef,
    /// Journal position fixed for the original check.
    pub through: JournalPosition,
    /// Time at which the independent check produced its result.
    pub checked_at: String,
}

/// Bounded inbox of Findings whose check and input still apply to their subjects.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingInbox {
    /// Newest admitted revisions first.
    pub findings: Vec<FindingInboxEntry>,
    /// Additional eligible Findings exist beyond this response.
    pub truncated: bool,
}

/// A listed Finding with a compact, reviewer-approved explanation.
#[derive(Debug, Deserialize, Serialize)]
pub struct FindingInboxEntry {
    /// Exact revision to open from the inbox.
    #[serde(flatten)]
    pub finding: Finding,
    /// The approved reason, when its original evidence is available.
    pub summary: Option<String>,
}

/// Immutable evidence and current applicability at the time of this read.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingDetail {
    /// The exact public Finding revision requested.
    pub finding: Finding,
    /// The approved check and input still apply to this observed subject.
    pub current: bool,
    /// Explanation explicitly shared by the independent reviewer, when readable.
    pub explanation: Option<FindingExplanation>,
}

/// The checked source and stored memory at one immutable Finding revision.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingEvidence {
    /// The qualified extraction linked to the checked write at its saved cut.
    pub extraction: EventRef,
    /// Text from the user turn that contains the approved source selection.
    pub source: Option<FindingExcerpt>,
    /// The stored memory with its approved selection, when available.
    pub memory: Option<FindingExcerpt>,
    /// Exact selection in a qualified recorded conversation, when available.
    pub conversation: Option<ConversationHighlight>,
}

/// Locates a checked selection in the existing authorized conversation attachment.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConversationHighlight {
    /// SHA-256 of the checked conversation's literal UTF-8 bytes.
    pub sha256: String,
    /// Length of those bytes, allowing a reader to reject a truncated capture.
    pub byte_length: usize,
    /// Position of the selection in UTF-16 code units for the Workbench.
    pub start: usize,
    /// Exactly the text at the selection's position.
    pub text: String,
}

/// Literal recorded text surrounding a reviewer-approved highlight.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingExcerpt {
    /// Verbatim text before the selection.
    pub before: String,
    /// The approved verbatim selection.
    pub highlight: String,
    /// Verbatim text after the selection.
    pub after: String,
    /// Earlier text from the same record is outside this excerpt.
    pub earlier: bool,
    /// Later text from the same record is outside this excerpt.
    pub later: bool,
}

/// A verified submission of the reviewed memory version to a model.
#[derive(Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingMemoryUse {
    /// Exact captured request that received the version.
    pub context: EventRef,
    /// Journal cut that includes both the check and the observed use.
    pub through: JournalPosition,
}

/// A reviewer-approved description and excerpts for a confirmed memory write violation.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingExplanation {
    /// A plain-language explanation approved for Workbench readers.
    pub reason: String,
    /// A unique excerpt of the offending committed write.
    pub write_excerpt: Option<String>,
    /// A unique excerpt at its original direct input slot.
    pub source_excerpt: Option<SourceExcerpt>,
}

/// Literal text in an exact ordered input to the committed write.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceExcerpt {
    /// Zero-based position in the direct inputs resolved for the check.
    pub slot: usize,
    /// Verbatim excerpt within the selected input slot.
    pub text: String,
}
