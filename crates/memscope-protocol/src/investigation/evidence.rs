//! Narrow, question-driven reads inside a single prepared investigation.
//!
//! Only the launcher names the Finding. A tool call can never select a
//! user, a source, a raw body identifier or a different history.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};
use uuid::Uuid;

use super::InvestigationEvidenceKind;
use crate::evidence::{EventRef, JournalPosition};
use crate::experiment::ExperimentRef;
use crate::finding::FindingRef;
use crate::observation::BusinessTime;

/// Start the assigned investigation.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct StartInvestigation {}

/// Move the edge of an existing excerpt without repeating the passage.
#[derive(Clone, Copy, Debug, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum Direction {
    /// Read the adjacent earlier bytes in this exact field.
    Earlier,
    /// Read the adjacent later bytes in this exact field.
    Later,
}

/// One field reachable from the assigned Finding. Only the operator's
/// starting selections are loaded before the Analyst asks a question.
#[derive(Clone, Copy, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedEvidenceKind {
    /// Text committed by the recorded write.
    StoredMemory,
    /// Input containing the independently reviewed source excerpt.
    SourceMessage,
    /// Verified previous version of the updated record.
    PreviousMemory,
    /// The earlier record's own trusted input before a later withdrawal.
    OriginalNotice,
    /// Memory fragment in the verified model request.
    ModelUse,
    /// Summary supplied to the extractor.
    ExtractionSummary,
    /// Earlier messages supplied to the extractor.
    ExtractionRecentMessages,
    /// Previous extraction outputs supplied to the extractor.
    ExtractionRecentMemories,
    /// Stored memories supplied to the extractor.
    ExtractionExistingMemories,
    /// New conversation text supplied to the extractor.
    ExtractionConversation,
    /// Calendar date supplied to the extractor to interpret relative time.
    ExtractionDate,
    /// Exact backend hit used in the verified request, with its return position.
    RecallSlot,
    /// Input of the explicitly selected task.
    TaskInput,
    /// Original submitted request of the selected task's verified invocation.
    TaskModelRequest,
    /// Observed final answer for that task.
    TaskAnswer,
    /// Another memory actually submitted to the failed repair's affected task.
    RepairCompanionMemory,
    /// Original user input independently bound to that memory's exact write.
    RepairCompanionSource,
}

impl LinkedEvidenceKind {
    /// Whether the selector requires a slot from the previous repair attempt.
    #[must_use]
    pub fn is_repair_companion(self) -> bool {
        matches!(
            self,
            Self::RepairCompanionMemory | Self::RepairCompanionSource
        )
    }
}

impl From<InvestigationEvidenceKind> for LinkedEvidenceKind {
    fn from(kind: InvestigationEvidenceKind) -> Self {
        match kind {
            InvestigationEvidenceKind::StoredMemory => Self::StoredMemory,
            InvestigationEvidenceKind::SourceMessage => Self::SourceMessage,
            InvestigationEvidenceKind::PreviousMemory => Self::PreviousMemory,
            InvestigationEvidenceKind::ModelUse => Self::ModelUse,
        }
    }
}

/// Resolve a gap along a verified connection to an observation.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct ReadLinkedEvidence {
    /// Missing fact to resolve.
    pub question: String,
    /// A relationship from the current Finding.
    pub kind: LinkedEvidenceKind,
    /// Omit initially, then follow available directions.
    pub continuation: Option<Direction>,
    /// Zero-based position listed in repair feedback, for a companion field only.
    pub repair_slot: Option<usize>,
}

/// A precise part of an approved, published comparison.
#[derive(Clone, Copy, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ComparisonPart {
    /// Independent decisions for each copy, excluding unpublished content.
    Outcome,
    /// Text of the recorded memory in the original copy.
    OriginalMemory,
    /// Text of the one proposed edit in the changed copy.
    ReplacementMemory,
    /// The task expected to expose the problem.
    AffectedTask,
    /// Response to that task before the intervention.
    OriginalAnswer,
    /// Response to that task after the intervention.
    CorrectedAnswer,
    /// The task that should remain unaffected by the edit.
    NormalTask,
    /// Baseline response for the unaffected task.
    NormalOriginalAnswer,
    /// Intervention response for the unaffected task.
    NormalCorrectedAnswer,
}

/// Select a public review or a single field of an already published comparison.
#[derive(Clone, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Publication {
    /// Reason explicitly released to readers of the Finding.
    Review,
    /// A listed comparison.
    Comparison {
        /// Decimal revision from the launcher's fixed list.
        revision: String,
        /// Read outcome first.
        part: ComparisonPart,
    },
}

/// Request one gap in the approved review or a related public comparison.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct ReadPublishedResult {
    /// Missing fact to resolve.
    pub question: String,
    /// An approved publication reachable from this Finding.
    pub result: Publication,
    /// Omit initially, then follow available directions.
    pub continuation: Option<Direction>,
}

/// Stable origin of a cited field. Only Core constructs these from resolved evidence.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Origin {
    /// An actual recording at the pinned Journal boundary.
    Recording {
        /// Relationship followed from the subject.
        field: LinkedEvidenceKind,
        /// Immutable source-scoped event identity.
        event: EventRef,
        /// Extraction input, model fragment or original recall slot.
        slot: Option<usize>,
        /// Journal receipt time, separate from the event's business time.
        received_at: String,
    },
    /// An original Journal field pinned to a slot in one failed repair attempt.
    RepairCompanion {
        /// The companion memory or its original source.
        field: LinkedEvidenceKind,
        /// Immutable identity of the failed isolated execution.
        experiment: Uuid,
        /// Zero-based recall position in the affected request.
        recall_position: usize,
        /// Immutable original write or extraction.
        event: EventRef,
        /// Byte offset of the original source message, when reading an extraction.
        source_offset: Option<usize>,
    },
    /// Explicitly published independent reason at this Finding revision.
    Review,
    /// One admitted result field. Never a handle to an experiment's private Journal.
    Comparison {
        /// Original immutable result identity.
        reference: ExperimentRef,
        /// Exact published field.
        part: ComparisonPart,
    },
}

/// An exact byte range in one resolved field. Offsets enclose whole UTF-8 scalars.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Citation {
    /// Source of the passage.
    pub origin: Origin,
    /// Inclusive byte offset within the resolved field.
    pub start: usize,
    /// Exclusive byte offset within the resolved field.
    pub end: usize,
}

/// A receipt from the shared evidence allowance for this connection.
#[derive(Debug, Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum Passage {
    /// New evidence with an exact citation and explicit continuation directions.
    Read {
        /// Local handle for the immutable location retained by Core.
        /// Cite it in this investigation without copying an event ID.
        citation: u8,
        /// Literal untrusted evidence. Omitted when identical bytes were already returned.
        #[serde(skip_serializing_if = "Option::is_none")]
        text: Option<String>,
        /// Handle containing identical text for a distinct occurrence.
        #[serde(skip_serializing_if = "Option::is_none")]
        same_text_as: Option<u8>,
        /// One-based position in the actual backend response, for a recall hit.
        #[serde(skip_serializing_if = "Option::is_none")]
        recall_position: Option<usize>,
        /// Original business time independently verified for this source message.
        #[serde(skip_serializing_if = "Option::is_none")]
        source_time: Option<Box<BusinessTime>>,
        /// More text is available immediately before the known region.
        earlier: bool,
        /// More text is available immediately after the known region.
        later: bool,
    },
    /// The request would repeat text already available to this peer.
    AlreadyRead {
        /// Handles covering the existing region in document order.
        citations: Vec<u8>,
    },
    /// This relation or authorized field could not be established.
    Unavailable,
}

/// Result of one field request, including the shared call allowance.
#[derive(Debug, Serialize)]
pub struct ReadReceipt {
    /// Remaining evidence calls, including repeat requests.
    pub reads_left: u8,
    /// The additional evidence, a prior handle or an explicit gap.
    pub passage: Passage,
}

/// A single operator-selected startup relationship.
#[derive(Debug, Serialize)]
pub struct StartingField {
    /// Identifies unavailable selections as well as available ones.
    pub kind: LinkedEvidenceKind,
    /// First bounded passage or a gap.
    pub passage: Passage,
}

/// Server-issued reference for an eligible comparison at launch time.
#[derive(Clone, Debug, Serialize)]
pub struct PublishedResult {
    /// Decimal identifier accepted only within this Finding.
    pub revision: String,
    /// Whether the reviewer also published the underlying answers.
    pub includes_text: bool,
}

/// Initial scope, goal and evidence for one investigation session.
#[derive(Debug, Serialize)]
pub struct InvestigationContext {
    /// Sole public Finding admitted by the launcher.
    pub finding: FindingRef,
    /// Goal the operator approved.
    pub question: String,
    /// Actual requirement violated in the independently confirmed Finding.
    pub requirement: String,
    /// Time of that independent confirmation.
    pub checked_at: String,
    /// Journal boundary pinned when this peer was admitted.
    pub through: JournalPosition,
    /// Only the evidence kinds selected at check approval.
    pub initial_evidence: Vec<StartingField>,
    /// The published reason and verified excerpts for this exact Finding.
    pub review: Option<Passage>,
    /// Private feedback on the first proposal, supplied only to its revision turn.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub revision_feedback: Option<RevisionFeedback>,
    /// Qualified failed answers from the one preceding candidate.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub repair_feedback: Option<RepairFeedback<usize>>,
    /// Up to eight currently readable comparisons pinned at launch.
    pub comparisons: Vec<PublishedResult>,
    /// Additional results outside this bounded scope were not included.
    pub comparisons_truncated: bool,
    /// Remaining allowance for additional calls.
    pub reads_left: u8,
}

/// Prior questions and the independent reviewer's reason for rejecting them.
#[derive(Debug, Serialize)]
pub struct RevisionFeedback {
    /// Previously proposed affected task.
    pub affected_task: String,
    /// Previously proposed normal task.
    pub normal_task: String,
    /// Bounded rejection reason. Accepted evaluation criteria remain private.
    pub reason: String,
}

/// Evidence released only to a revision of a rejected native patch.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
#[serde(bound(deserialize = "T: Deserialize<'de>"))]
pub struct RepairFeedback<T = RepairCompanion> {
    /// Preserve the original affected task.
    pub affected_task: String,
    /// Preserve the original normal task.
    pub normal_task: String,
    /// The exact rejected replacement.
    pub replacement: String,
    /// Concerns bound to the frozen tasks and criteria.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub covered_concerns: Vec<usize>,
    /// Actual answer when the affected task failed.
    pub affected_answer: Option<String>,
    /// Actual answer when the normal task regressed.
    pub normal_answer: Option<String>,
    /// Established failed obligations, without private evaluation material.
    pub reasons: Vec<crate::finding::InvestigationStop>,
    /// Verified companions. The Analyst receives their allowed positions only.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub related_memories: Vec<T>,
}

/// Owner-only locator for a verified unchanged memory in the affected request.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RepairCompanion {
    /// Zero-based recall position in the failed treatment request.
    pub recall_position: usize,
    /// Its exact write in the original Journal.
    pub write: EventRef,
}

impl RepairFeedback {
    /// Transfer the failed obligations and their allowed slots without owner locators.
    #[must_use]
    pub fn for_peer(self) -> RepairFeedback<usize> {
        let Self {
            affected_task,
            normal_task,
            replacement,
            covered_concerns,
            affected_answer,
            normal_answer,
            reasons,
            related_memories,
        } = self;
        RepairFeedback {
            affected_task,
            normal_task,
            replacement,
            covered_concerns,
            affected_answer,
            normal_answer,
            reasons,
            related_memories: related_memories
                .into_iter()
                .map(|memory| memory.recall_position)
                .collect(),
        }
    }
}
