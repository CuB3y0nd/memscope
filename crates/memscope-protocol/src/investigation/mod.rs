//! Operator choices and scoped reads for one Analyst investigation.

pub mod evidence;
pub mod proposal;

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

use crate::evidence::{EventRef, JournalPosition};
use crate::finding::FindingRef;

/// A verified relationship an investigation can follow from its Finding.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, JsonSchema, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum InvestigationEvidenceKind {
    /// The exact version committed by the checked write.
    StoredMemory,
    /// The original user message containing the independently reviewed excerpt.
    SourceMessage,
    /// Captured native predecessor of a state transition.
    PreviousMemory,
    /// The exact fragment from this version observed in a model request.
    ModelUse,
}

/// When to prepare evidence for investigation, separately from checking.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum InvestigationTrigger {
    /// An engineer explicitly prepares the investigation from a Finding.
    Manual,
    /// Prepare after a current, independently confirmed violation is published.
    OnConfirmedViolation,
}

/// Operator-approved startup evidence for a particular check revision.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InvestigationSettings {
    /// Approved investigation goal. An omitted goal uses the template shown at approval.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub question: Option<String>,
    /// When the Journal should prepare the investigation.
    pub trigger: InvestigationTrigger,
    /// Evidence to include at the outset. An empty set sends only the question
    /// and Finding reference, with the same permission to request a follow-up.
    pub initial_evidence: Vec<InvestigationEvidenceKind>,
}

/// One authorized piece of recorded evidence, or an explicit missing link.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InvestigationEvidence {
    /// The exact relationship requested from this Finding.
    pub kind: evidence::LinkedEvidenceKind,
    /// The event that recorded the content, when the relation resolves.
    pub event: Option<EventRef>,
    /// Bounded literal evidence, absent when the relation or text is unavailable.
    pub text: Option<String>,
    /// The returned text represents only a portion of the recorded field.
    pub truncated: bool,
}

/// Optional exact reply an engineer asked the Analyst to investigate.
#[derive(Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InvestigationPreparation {
    /// A captured task result that received the reviewed memory version.
    pub task_result: Option<EventRef>,
}

/// An authorized completed task that received the reviewed memory version.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InvestigationTask {
    /// Exact recorded reply selected when preparing the investigation.
    pub result: EventRef,
    /// A bounded excerpt of the recorded task input.
    pub input: Option<String>,
    /// Time the Journal received the completed task result.
    pub recorded_at: String,
}

/// Preview the actual startup evidence at the stated Journal cutoff.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InvestigationPreview {
    /// The only Finding this investigation can read from.
    pub finding: FindingRef,
    /// The unresolved question to investigate after independent confirmation.
    pub question: String,
    /// Journal position at which the initial evidence and follow-up links resolve.
    pub through: JournalPosition,
    /// Preparation is recorded. Model dispatch has separate authority and budgeting.
    pub prepared: bool,
    /// The explicitly selected reply, if preparation was report-driven.
    pub focused_task: Option<InvestigationTask>,
    /// Up to eight completed tasks with verified use, newest first.
    pub available_tasks: Vec<InvestigationTask>,
    /// Exactly the selected startup evidence, including unavailable selections.
    pub initial_evidence: Vec<InvestigationEvidence>,
}
