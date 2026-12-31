//! Transport-neutral references and requests for checks on actual observations.

mod reference;
pub mod review;
mod semantic;

pub use reference::{
    ApprovedReference, BoundReference, CheckInputDataRef, CheckInputRef, ImportReference,
    ImportSource, ImportedReference, LoaderSource, PlannedTaskInput, ReferenceCutoff,
    ReferenceInput, ReferencePlacement, ReferenceProvenance, ReferenceSource,
};
pub use semantic::{RepairStateScope, SemanticRequest, SemanticText};

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::evidence::{EventRef, JournalPosition};
use crate::investigation::{InvestigationEvidenceKind, InvestigationSettings};

/// Approved binding with its immutable revision.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckRef {
    /// Core-assigned identity of this approved binding revision.
    pub id: String,
    /// Exact positive decimal revision.
    pub revision: String,
}

/// The approved check definition without independent inputs.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckExplanation {
    /// Condition for this approval, with any preset question resolved.
    pub statement: String,
    /// Profile used to locate the authorized evidence.
    pub preset: CheckPreset,
    /// Exact condition retained from approval.
    pub question: CheckQuestion,
    /// Analyst settings explicitly approved for this revision.
    pub investigation: Option<InvestigationSettings>,
    /// Personal statements may serve as independent references.
    pub attestation_allowed: bool,
    /// This approval accepts explicitly empty independent references.
    pub empty_reference_allowed: bool,
    /// Approval established the obligation to supply these facts.
    pub fact_supply_verified: bool,
}

/// Decision from applying one approved check to one actual subject.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckOutcome {
    /// The check applied and every requirement was true.
    Satisfied,
    /// The check applied and a requirement was false.
    Violated,
    /// Evidence could not establish applicability or the result.
    Inconclusive,
    /// The recorded facts establish that the guard was false.
    NotApplicable,
}

/// How subjects become eligible for an approved check binding.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckMode {
    /// An investigator or approved verification plan selects each subject.
    #[default]
    Selected,
    /// Committed matches are admitted after the binding takes effect.
    Continuous,
}

/// An evidence profile that supplies the operands for a registered check.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckPreset {
    /// A confirmed memory write and its complete, qualified original inputs.
    SourceFidelity,
    /// The selected task reached a completed terminal outcome.
    TaskCompletion,
    /// Complete task output assessed against the independent expectations.
    TaskBehavior,
    /// A native update assessed against an independently approved change notice.
    StateTransition,
    /// A complete state inventory assessed against applicable independent facts.
    EffectiveState,
    /// The qualified retrieval must supply the independently required facts.
    RecallCoverage,
    /// Verified memory fragments at a planned invocation must supply the facts.
    ContextCoverage,
}

/// The condition chosen by the operator for the approved evidence profile.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CheckQuestion {
    /// Use the selected preset's condition.
    Preset,
    /// Send an operator-authored condition with the same authorized evidence.
    Custom {
        /// Condition passed to independent review as data.
        text: String,
    },
}

/// Source identity and registered role available to a check operator.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BindingSource {
    /// Registered Journal source.
    pub id: String,
    /// Backend or execution hook.
    pub kind: String,
}

/// Starting point displayed in the registered check editor.
#[derive(Debug, Serialize)]
pub struct CheckTemplate {
    /// Operator-facing label.
    pub name: &'static str,
    /// Evidence available to the question.
    pub preset: CheckPreset,
    /// Required role of the source.
    pub source_kind: &'static str,
    /// Matching observation kind on the Journal wire.
    pub subject_kind: &'static str,
    /// Whether future matching commits can be selected automatically.
    pub continuous: bool,
    /// Whether independent review supports a custom question.
    pub custom_question: bool,
    /// Whether an independent reference must be supplied.
    pub requires_reference: bool,
    /// Initial question when the template is selected.
    pub statement: String,
    /// Exact condition that the template submits.
    pub question: CheckQuestion,
    /// Available evidence choices for this profile.
    pub investigation_evidence: Vec<InvestigationEvidenceKind>,
    /// Suggested startup context and investigation trigger.
    pub investigation: InvestigationSettings,
}

/// Evidence of a qualified native creation or update and its trusted notice.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TransitionEvidence {
    /// Task entry supplied by the deployment-authorized change principal.
    pub notice: EventRef,
    /// Verified predecessor. A confirmed creation has no previous version.
    pub prior_version_id: Option<String>,
    /// The earlier record's own authority when the reviewed notice is later.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub original_notice: Option<EventRef>,
    /// Distinct write observed for the later notice. It does not prove the
    /// earlier record was retired.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub replacement_version_id: Option<String>,
}

/// Save a registered check and choose the committed observations that trigger it.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApproveRegisteredCheck {
    /// Client identity for an exact retry.
    pub request_id: Uuid,
    /// Immutable evidence selection.
    pub preset: CheckPreset,
    /// Operator-facing short name.
    pub name: String,
    /// Condition to review.
    pub question: CheckQuestion,
    /// Authorized source in the role required for the preset.
    pub source_id: String,
    /// Admission mode.
    pub mode: CheckMode,
    /// Initial Analyst evidence and timing, separate from independent checking.
    pub investigation: InvestigationSettings,
    /// Hold the check and all results for the local owner.
    #[serde(default)]
    pub private: bool,
    /// Independent reason for applying the check in this scope.
    pub basis: Option<String>,
    /// Allow explicitly approved personal statements as reference data.
    #[serde(default)]
    pub attestation_allowed: bool,
    /// Accept an independently approved empty collection, distinct from missing data.
    #[serde(default)]
    pub empty_reference_allowed: bool,
    /// Independent approval confirms this scope must supply the required facts.
    #[serde(default)]
    pub fact_supply_verified: bool,
    /// Exact approval being replaced, if this is an edit.
    pub replaces: Option<CheckRef>,
}

/// Inspect one permitted observation before approving the proposed settings.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PreviewCheck {
    /// Proposed settings. Preview never persists an approval or consumes a request ID.
    pub approval: ApproveRegisteredCheck,
    /// Actual event selected for a read-only example.
    pub subject: EventRef,
}

/// Ordered input occurrence in a preview. Repeated bodies retain separate slots.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckEvidenceSlot {
    /// Owner of this observation at the preview boundary.
    pub event: EventRef,
    /// Relationship to the subject, such as a supplied extraction input.
    pub role: String,
    /// Original zero-based occurrence within the owning evidence.
    pub slot: usize,
    /// Byte length of the available original text.
    pub bytes: usize,
    /// Authorized excerpt, or none when there is no remaining display allowance.
    pub text: Option<String>,
    /// Whether the preview omits part or all of the available text.
    pub truncated: bool,
}

/// Evidence and local work estimate before registration. Preview never dispatches a model.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckPreview {
    /// Actual source and event.
    pub subject: EventRef,
    /// Inclusive Journal position used to qualify the evidence.
    pub through: JournalPosition,
    /// UTF-8 text bytes in the proposed review requests, excluding transport framing.
    pub review_bytes: usize,
    /// Number of independent judgments required with the available evidence.
    pub requests: usize,
    /// Ordered excerpts from the permitted observations.
    pub evidence: Vec<CheckEvidenceSlot>,
    /// Missing prerequisites and unavailable evidence.
    pub gaps: Vec<String>,
}

/// Inspect the current authorized inputs and registration for a check and event.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrepareCheck {
    /// Exact approved revision.
    pub check: CheckRef,
    /// Immutable recorded event.
    pub subject: EventRef,
    /// Optional exact job from the review queue. The check and subject must match.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub job_id: Option<String>,
}

/// Register an explicit historical check using the current approved reference.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RunCheck {
    /// Exact approved revision selected for this observation.
    pub check: CheckRef,
    /// Actual source and event.
    pub subject: EventRef,
    /// The currently visible binding, or null if there is none.
    #[serde(deserialize_with = "Option::deserialize")]
    pub expected_input: Option<CheckInputRef>,
    /// Client-generated submission identity, retained when retrying.
    pub request_id: Uuid,
    /// The operator explicitly approves this data for the selected observation.
    pub reference: Option<ReferenceInput>,
    /// Explicit confirmation that the reference applies to this subject.
    #[serde(default)]
    pub confirm_applicability: bool,
    /// Explicit approval to replace the previously displayed binding.
    #[serde(default)]
    pub replace_existing: bool,
}

/// One active check available for selection.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckApproval {
    /// Actual approved binding revision.
    pub check: CheckRef,
    /// Check name shown to the operator.
    pub name: String,
    /// Actual registered source required by this binding.
    pub source_id: String,
    /// Declared event kind on the Journal wire.
    pub subject_kind: String,
    /// Admission mode fixed at approval time.
    pub mode: CheckMode,
    /// Whether qualification requires independently approved reference data.
    pub requires_reference: bool,
}

/// Read-only preparation for checking an actual subject.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckPreparation {
    /// Approved binding and reference policy.
    pub check: CheckApproval,
    /// Actual selected observation.
    pub subject: EventRef,
    /// Evidence available at this preparation boundary.
    pub preview: CheckPreview,
    /// Authorized independent input for the selected subject or exact review job.
    pub current: Option<BoundReference>,
    /// Same-check approved references that this caller can explicitly reuse.
    pub reusable: Vec<ApprovedReference>,
    /// Whether the binding accepts a check for this subject.
    pub can_run: bool,
    /// Whether the approved check accepts a personal statement.
    pub attestation_allowed: bool,
    /// Whether the approved obligation permits explicitly empty reference data.
    pub empty_reference_allowed: bool,
    /// Known capture, permission or evaluation gaps.
    pub gaps: Vec<String>,
    /// Existing selection and latest durable work identifiers, if selected.
    pub registration: Option<CheckRegistration>,
    /// Only a granted, active public write review provides a submission binding.
    pub review: Option<review::WriteReview>,
}

/// Durable registration for one logical check and its submitted revision.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckRegistration {
    /// Logical identity shared across approved input revisions.
    pub id: String,
    /// Exact frozen subject input.
    pub input: Option<CheckInputRef>,
    /// Retained result when already evaluated.
    pub check_id: Option<String>,
    /// Durable independent work, when a semantic decision is required.
    pub job_id: Option<String>,
    /// State of the submitted check revision.
    pub status: CheckStatus,
}

/// Evaluation state kept separate from the four-valued result.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckStatus {
    /// A verified independent judgment is outstanding.
    Pending,
    /// A result is recorded and may be inspected.
    Evaluated,
}

/// How Core reached the recorded result.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckMethod {
    /// Recorded facts or an evidence gap determined the outcome.
    Local,
    /// Independent assessment over the exact admitted evidence.
    IndependentReview,
}

/// Immutable result under the same authorization for HTTP and MCP.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckResult {
    /// Opaque result identity assigned by Core.
    pub check_id: String,
    /// Actual approved binding.
    pub check: CheckRef,
    /// Name of the selected check.
    pub check_name: String,
    /// Actual source-local subject.
    pub subject: EventRef,
    /// Inclusive Journal knowledge boundary chosen by Core.
    pub through: JournalPosition,
    /// Recorded evaluation time.
    pub checked_at: String,
    /// Exact independent input, when available.
    pub input: Option<CheckInputRef>,
    /// Method that established this outcome.
    pub method: CheckMethod,
    /// Version of the method used for this outcome.
    pub method_version: u16,
    /// Outcome of applying the approved check.
    pub outcome: CheckOutcome,
    /// Truth of each evaluated requirement in the approved order.
    pub requirements: Vec<Option<bool>>,
    /// Whether a scoped state judgment lacked authorized citation evidence.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub state_scope_invalid: bool,
    /// Explanation of known evidence limits.
    pub gaps: Vec<String>,
    /// Reviewer-approved uncertainty tied to the exact public check operands.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub uncertainty: Option<ReviewUncertainty>,
}

/// What a public independent write review could not establish.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReviewUncertainty {
    /// Short name of the unresolved fact.
    pub headline: String,
    /// What the evidence leaves open.
    pub explanation: String,
    /// Verbatim excerpt of the committed write.
    pub stored_excerpt: String,
    /// Verbatim excerpts of the direct inputs.
    pub source_excerpts: Vec<String>,
}
