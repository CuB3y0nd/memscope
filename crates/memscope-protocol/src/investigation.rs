//! Operator choices and scoped reads for one Analyst investigation.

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
    pub kind: InvestigationEvidenceKind,
    /// The event that recorded the content, when the relation resolves.
    pub event: Option<EventRef>,
    /// Bounded literal evidence, absent when the relation or text is unavailable.
    pub text: Option<String>,
    /// The returned text represents only a portion of the recorded field.
    pub truncated: bool,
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
    /// Exactly the selected startup evidence, including unavailable selections.
    pub initial_evidence: Vec<InvestigationEvidence>,
}

/// Request one particular missing field at the current investigation boundary.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct ReadInvestigationEvidence {
    /// The specific gap this field should resolve. It grants no additional scope.
    pub question: String,
    /// The verified relationship to follow from the already authorized Finding.
    pub kind: InvestigationEvidenceKind,
}
