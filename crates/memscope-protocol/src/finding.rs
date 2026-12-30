//! Transport-neutral read model for Findings backed by independent checks.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

use crate::check::{CheckRef, CheckResult};
use crate::evidence::{ContentField, EventRef, JournalPosition};
use crate::observation::BusinessTime;

/// Exact request to read a public Finding under the caller's current grant.
#[derive(Clone, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingRef {
    /// Stable Finding identity.
    pub id: String,
    /// Positive canonical decimal revision. The reader must supply the exact revision.
    pub revision: String,
}

/// One complete protection index leased to an isolated deployment.
#[derive(Debug, Serialize)]
pub struct MemoryProtectionIndex {
    /// Backend source whose Findings are covered.
    pub backend_source: String,
    /// Execution source allowed to use this index.
    pub execution_source: String,
    /// The qualified native namespace.
    pub native_scope: String,
    /// The exact lifetime of that namespace.
    pub scope_lifecycle: String,
    /// Local Unix time in milliseconds at which this index expires.
    pub expires_at_ms: u64,
    /// Passed versions and current findings within this scope.
    pub entries: Vec<ReviewedMemoryVersion>,
}

/// An exact native write that passed review or has a current public Finding.
#[derive(Debug, Serialize)]
pub struct ReviewedMemoryVersion {
    /// Native record identity inside the index's scope and lifecycle.
    pub native_id: String,
    /// Canonical decimal native write position.
    pub position: String,
    /// Digest of the exact write body, used to verify the returned slot.
    pub body_sha256: String,
    /// Current public Finding. A null value certifies all applicable reviews passed.
    pub finding: Option<FindingRef>,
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
    /// Current public work on this exact revision. A stop never retracts the check.
    pub investigation: Option<InvestigationProgress>,
    /// Actual source-local subject of the check.
    pub subject: EventRef,
    /// Journal position fixed for the original check.
    pub through: JournalPosition,
    /// Time at which the independent check produced its result.
    pub checked_at: String,
}

/// Progress derived from the prepared investigation, dispatched work and
/// independently bound results. No model prose or private inputs are included.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "stage", rename_all = "snake_case", deny_unknown_fields)]
pub enum InvestigationProgress {
    /// Evidence is ready. The Analyst has not started.
    Prepared,
    /// The Analyst received the exact grant.
    Investigating,
    /// The Analyst submitted an explanation without an edit.
    HypothesisReady,
    /// The proposed edit has not yet passed independent review.
    PatchProposed,
    /// An independent reviewer is screening the proposed tasks.
    ReviewingTasks,
    /// Both tasks and their independent requirements passed review.
    AwaitingComparison,
    /// The original and edited workloads have been admitted.
    Comparing,
    /// The verification reviewer has received the observed answers.
    Evaluating,
    /// One or more independently established conditions prevent further work.
    Stopped {
        /// Only enumerated reasons, never internal diagnostics or answer keys.
        reasons: Vec<InvestigationStop>,
    },
}

/// Bounded explanations for the Workbench. Each reason names a missing proof.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum InvestigationStop {
    /// The latest completed Analyst turn did not register a proposal.
    NoProposal,
    /// A task gives away the answer or presupposes the disputed event.
    LeadingQuestion,
    /// Both questions exercise the same fact.
    MissingControl,
    /// A proposed task cannot verify the flagged discrepancy from the source.
    UnsupportedTask,
    /// A complete pair of experiment results is unavailable.
    Inconclusive,
    /// Independent task review did not establish the criteria for an experiment.
    TaskReviewInconclusive,
    /// The original copy's captured evidence is incomplete.
    ControlCaptureIncomplete,
    /// The edited copy's captured evidence is incomplete.
    TreatmentCaptureIncomplete,
    /// The original copy's memory state could not be verified.
    ControlStateUndetermined,
    /// The edited copy's memory state could not be verified.
    TreatmentStateUndetermined,
    /// The independent review cited evidence outside a scoped state obligation.
    StateReviewOutOfScope,
    /// The original copy's state review exceeded its approved evidence.
    ControlStateReviewOutOfScope,
    /// The edited copy's state review exceeded its approved evidence.
    TreatmentStateReviewOutOfScope,
    /// The sealed evidence exceeds the limit for independently reviewing a repair.
    StateReviewEvidenceLimit,
    /// The original copy's affected answer could not be verified.
    ControlAffectedAnswerUndetermined,
    /// The edited copy's affected answer could not be verified.
    TreatmentAffectedAnswerUndetermined,
    /// The original copy's normal answer is missing or could not be verified.
    ControlNormalAnswerUndetermined,
    /// The edited copy's normal answer is missing or could not be verified.
    TreatmentNormalAnswerUndetermined,
    /// The original memory state did not fail the independent check.
    StateNotReproduced,
    /// The original answer did not reproduce every targeted fault.
    ImpactNotReproduced,
    /// A clean baseline was unavailable for the normal task.
    BaselineFailed,
    /// The edited state still failed its independent check.
    StateNotFixed,
    /// The edited copy still gave a failing answer.
    AnswerNotFixed,
    /// The normal task passed before the edit and failed after it.
    Regression,
    /// A passing normal task lacked comparable, verified use of the record in both copies.
    NormalTaskUseUnverified,
    /// The proposed edit could not be traced through the actual requests.
    ComparisonUseUnverified,
    /// The disposable execution exceeded its local deadline before review.
    ExecutionTimedOut,
    /// The worker could not finish its assigned operation.
    Interrupted,
}

impl InvestigationStop {
    /// A revision can address a decisive state or behavioral failure only
    /// when the original fault, control and evidence were established.
    #[must_use]
    pub fn permits_repair_revision(reasons: &[Self]) -> bool {
        !reasons.is_empty()
            && reasons.iter().all(|reason| {
                matches!(
                    reason,
                    Self::StateNotFixed | Self::AnswerNotFixed | Self::Regression
                )
            })
    }
}

/// What the reviewer could not establish for part of the edited memory.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StateGapKind {
    /// Date, time or duration of the recorded fact.
    Timing,
    /// The people, records or situations the fact applies to.
    Scope,
    /// Who reported or authorized the fact.
    Attribution,
    /// A fact with no clear support in the recorded source.
    SourceSupport,
}

/// Public explanation selected by the reviewer, grounded in the actual edit.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StateGap {
    /// Which qualification remains unverified.
    pub kind: StateGapKind,
    /// An exact excerpt of the recorded replacement, at most 180 UTF-8 bytes.
    pub excerpt: String,
}

impl StateGap {
    /// Require one exact, bounded occurrence in the recorded replacement.
    #[must_use]
    pub fn cites(&self, replacement: &str) -> bool {
        !self.excerpt.trim().is_empty()
            && self.excerpt.len() <= 180
            && !self.excerpt.chars().any(char::is_control)
            && replacement
                .find(&self.excerpt)
                .is_some_and(|start| Some(start) == replacement.rfind(&self.excerpt))
    }
}

/// Exact attempt history, projected without private evaluation criteria.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RepairAttempt {
    /// Immutable comparison identity.
    pub experiment: uuid::Uuid,
    /// Candidate number within this Finding.
    pub candidate: u8,
    /// Relative order of this execution.
    pub execution: u8,
    /// The comparison passed independent verification, even if later withdrawn.
    pub verified: bool,
    /// The current authorization and evidence permit one candidate revision.
    pub revisable: bool,
    /// Verified reasons this comparison could not qualify.
    pub stops: Vec<InvestigationStop>,
    /// Explicitly released text from a comparable failed experiment.
    pub evidence: Option<crate::experiment::RecoveryEvidence>,
    /// Released reason attached to an exact replacement in the edited copy.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub state_gap: Option<StateGap>,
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

/// Workbench list of current public check exceptions, newest decision first.
#[derive(Debug, Serialize)]
pub struct FindingPage {
    /// Confirmed violations and checks for which evidence could not decide.
    pub items: Vec<FindingListItem>,
    /// Exact public check at the end of this page, if another page is available.
    pub next: Option<String>,
}

/// A list entry preserves the distinction between a Finding and its check.
#[derive(Debug, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum FindingListItem {
    /// A confirmed violation with the same workflow as an exact Finding read.
    Violation {
        /// The existing Finding and its recorded progress.
        entry: FindingInboxEntry,
    },
    /// A check without a decisive outcome or a Finding revision.
    Inconclusive {
        /// The exact public check result, including any recorded evidence gap.
        check: CheckResult,
        /// Short retained observation text, when available.
        preview: Option<String>,
    },
}

/// Immutable evidence and current applicability at the time of this read.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingDetail {
    /// The exact public Finding revision requested.
    pub finding: Finding,
    /// The approved check and input still apply to this observed subject.
    pub current: bool,
    /// Exact prior version and notice used to qualify a public state transition.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub transition: Option<crate::check::TransitionEvidence>,
    /// Explanation explicitly shared by the independent reviewer, when readable.
    pub explanation: Option<FindingExplanation>,
    /// Failed and passing executions retained for this exact revision.
    pub repair_attempts: Vec<RepairAttempt>,
}

/// The checked source and stored memory at one immutable Finding revision.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingEvidence {
    /// The qualified extraction linked to the checked write at its saved cut.
    pub extraction: EventRef,
    /// Text from the user turn that contains the approved source selection.
    pub source: Option<FindingExcerpt>,
    /// Verified business time of the quoted original task message.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source_time: Option<BusinessTime>,
    /// The stored memory with its approved selection, when available.
    pub memory: Option<FindingExcerpt>,
    /// Exact selection in a qualified recorded conversation, when available.
    pub conversation: Option<ConversationHighlight>,
}

/// Locates a checked selection in the existing authorized conversation attachment.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConversationHighlight {
    /// Captured extraction field containing the selected conversation.
    pub field: ContentField,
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
    /// Unique excerpts in the direct inputs, at most four for a state transition.
    pub source_excerpts: Vec<SourceExcerpt>,
    /// Additional discrepancies considered for the same write.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub concerns: Vec<FindingConcern>,
}

/// A separately assessed discrepancy within one write.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingConcern {
    /// Brief name for the disputed fact or decision.
    pub headline: String,
    /// Reader-facing explanation of the difference.
    pub reason: String,
    /// Unique text in the exact committed version.
    pub write_excerpt: String,
    /// Literal text in the direct inputs.
    pub source_excerpt: SourceExcerpt,
    /// The specific missing evidence for an unresolved concern. Null if confirmed.
    pub evidence_needed: Option<String>,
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
