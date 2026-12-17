//! Transport-neutral references and requests for checks on actual observations.

mod semantic;

pub use semantic::{SemanticJudgment, SemanticRequest, SemanticText};

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::{EventRef, JournalPosition};

/// Approved binding with its immutable revision.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RuleRef {
    /// Core-assigned identity of this approved binding revision.
    pub id: String,
    /// Exact positive decimal revision.
    pub revision: String,
}

/// The approved check definition without independent inputs.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(untagged, deny_unknown_fields)]
pub enum RuleExplanation {
    /// Fixed description of a registered check.
    Registered {
        /// What the independently evaluated check establishes.
        statement: String,
        /// Profile used to locate the authorized evidence.
        preset: CheckPreset,
        /// Condition retained from approval.
        question: CheckQuestion,
    },
    /// The selected declaration and its authored criteria.
    Specification {
        /// Referenced declarations and selected rule in frozen source order.
        declaration: String,
        /// Resolved criterion texts used by this declaration.
        criteria: Vec<String>,
    },
}

/// Approved independent data that may be bound to more than one subject.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RuleInputDataRef {
    /// Core-assigned data identity.
    pub id: String,
    /// Exact positive decimal revision.
    pub revision: String,
}

/// Applicable independent reference for one rule and observation.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RuleInputRef {
    /// Core-assigned subject binding identity, shared by its corrections.
    pub id: String,
    /// Exact positive decimal revision.
    pub revision: String,
}

/// Decision from applying one approved rule to one actual subject.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckOutcome {
    /// The rule applied and every requirement was true.
    Satisfied,
    /// The rule applied and a requirement was false.
    Violated,
    /// Evidence could not establish applicability or the result.
    Inconclusive,
    /// The recorded facts establish that the guard was false.
    NotApplicable,
}

/// How subjects become eligible for an approved rule binding.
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

/// Starting point displayed in the registered check editor.
#[derive(Debug, Serialize)]
pub struct CheckTemplate {
    /// Operator-facing label.
    pub name: &'static str,
    /// Evidence available to the question.
    pub preset: CheckPreset,
    /// Initial question when the template is selected.
    pub statement: String,
    /// Exact condition that the template submits.
    pub question: CheckQuestion,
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
    /// Authorized Backend Adapter source.
    pub source_id: String,
    /// Admission mode.
    pub mode: CheckMode,
    /// Hold the check and all results for the local owner.
    #[serde(default)]
    pub private: bool,
    /// Exact approval being replaced, if this is an edit.
    pub replaces: Option<RuleRef>,
}

/// Inspect the current authorized inputs and registration for a rule and event.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrepareCheck {
    /// Exact approved revision.
    pub rule: RuleRef,
    /// Immutable recorded event.
    pub subject: EventRef,
}

/// Source of a human-supplied reference. Authority is resolved by Core.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum ReferenceSource {
    /// Authenticated independent statement where the approved policy permits it.
    Attestation {
        /// Optional attribution supplied by the actual approver.
        note: Option<String>,
    },
    /// Text from an already approved independent content owner.
    ExistingContent {
        /// Exact existing independent data revision.
        owner: RuleInputDataRef,
        /// Zero-based text position within that owner.
        slot: usize,
    },
    /// Original external text and a locator independently verified by the approver.
    Excerpt {
        /// Source, edition and locator sufficient to find the original.
        origin: String,
        /// Original text, preserved separately from any transformed reference.
        excerpt: String,
    },
}

/// Explicit approval of new text or reuse of a known independent revision.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum ReferenceInput {
    /// New independently supplied texts.
    New {
        /// Complete authorized ordered string array.
        texts: Vec<String>,
        /// Source with its original material or exact independent owner.
        source: ReferenceSource,
    },
    /// Existing approved independent data.
    Reuse {
        /// Core validates its rule, scope and availability.
        data: RuleInputDataRef,
    },
}

/// Register an explicit historical check using the current approved reference.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RunCheck {
    /// Exact approved revision selected for this observation.
    pub rule: RuleRef,
    /// Actual source and event.
    pub subject: EventRef,
    /// The currently visible binding, or null if there is none.
    #[serde(deserialize_with = "required_nullable")]
    pub expected_input: Option<RuleInputRef>,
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

/// Enforce presence of a nullable precondition.
fn required_nullable<'de, D: serde::Deserializer<'de>>(
    source: D,
) -> Result<Option<RuleInputRef>, D::Error> {
    Option::deserialize(source)
}

/// Visible source metadata. Original material is owned within the reference.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum ReferenceProvenance {
    /// An explicitly identified independent approver's own statement.
    Attestation {
        /// Optional author-supplied source note.
        note: Option<String>,
    },
    /// Independently approved text at a fixed slot.
    ExistingContent {
        /// Original independent data revision.
        owner: RuleInputDataRef,
        /// Position in the original reference.
        slot: usize,
    },
    /// Independently checked external material.
    Excerpt {
        /// Location and version of the original text.
        origin: String,
    },
    /// Data approved by the independent benchmark loader.
    Benchmark {
        /// Location in the published dataset.
        sample_locator: String,
    },
}

/// Authorized reference content already stored by Core.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApprovedReference {
    /// Approved independent data revision eligible for explicit reuse.
    pub data: RuleInputDataRef,
    /// Actual text slots retained byte-for-byte.
    pub texts: Vec<String>,
    /// Visible provenance of the reference.
    pub source: ReferenceProvenance,
}

/// Current reference binding and visible independent text.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BoundReference {
    /// Exact binding precondition needed for a correction.
    pub input: RuleInputRef,
    /// Independently approved text and provenance.
    pub reference: ApprovedReference,
}

/// One selectable rule kept separate from an installed source draft.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckRule {
    /// Actual approved binding revision.
    pub rule: RuleRef,
    /// Declaration name shown to the operator.
    pub name: String,
    /// Actual registered source required by this binding.
    pub source_id: String,
    /// Declared event kind on the Journal wire.
    pub subject_kind: String,
    /// Admission mode fixed at approval time.
    pub mode: CheckMode,
    /// Compiled parameter name, if the declaration has one.
    pub parameter: Option<String>,
}

/// Read-only preparation for checking an actual subject.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckPreparation {
    /// Approved binding and parameter.
    pub rule: CheckRule,
    /// Actual selected observation.
    pub subject: EventRef,
    /// Currently applicable authorized independent input.
    pub current: Option<BoundReference>,
    /// Same-rule approved references that this caller can explicitly reuse.
    pub reusable: Vec<ApprovedReference>,
    /// Whether the binding accepts a check for this subject.
    pub can_run: bool,
    /// Whether the approved rule accepts a personal statement.
    pub attestation_allowed: bool,
    /// Whether the approved obligation permits explicitly empty reference data.
    pub empty_reference_allowed: bool,
    /// Known capture, permission or evaluation gaps.
    pub gaps: Vec<String>,
    /// Existing selection and latest durable work identifiers, if selected.
    pub registration: Option<CheckRegistration>,
}

/// Durable registration for one logical check and its submitted revision.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckRegistration {
    /// Logical identity shared across approved input revisions.
    pub id: String,
    /// Exact frozen subject input.
    pub input: Option<RuleInputRef>,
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

/// Immutable result under the same authorization for HTTP and MCP.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckResult {
    /// Opaque result identity assigned by Core.
    pub check_id: String,
    /// Actual approved binding.
    pub rule: RuleRef,
    /// Name of the selected declaration.
    pub rule_name: String,
    /// Actual source-local subject.
    pub subject: EventRef,
    /// Inclusive Journal knowledge boundary chosen by Core.
    pub through: JournalPosition,
    /// Recorded evaluation time.
    pub checked_at: String,
    /// Exact independent input, when available.
    pub input: Option<RuleInputRef>,
    /// Outcome of applying the approved rule.
    pub outcome: CheckOutcome,
    /// Truth of each evaluated requirement in source order.
    pub requirements: Vec<Option<bool>>,
    /// Explanation of known evidence limits.
    pub gaps: Vec<String>,
}

/// The actual cutoff of one independent benchmark annotation.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReferenceCutoff {
    /// Original number of eligible sessions.
    pub session_count: usize,
    /// Original time representation and precision, when supplied by the corpus.
    pub original_time: Option<String>,
}

/// Provenance from the qualified independent loader.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum LoaderSource {
    /// Original dataset artifact and exact annotation selection.
    Benchmark {
        /// Original pinned dataset revision.
        dataset_revision: String,
        /// SHA-256 of the input file checked by the loader.
        file_digest: String,
        /// Original sample identity.
        sample_locator: String,
        /// Exact annotation path within that sample.
        annotation_locator: String,
        /// Original history and clock boundary.
        cutoff: ReferenceCutoff,
        /// Approved deterministic conversion revision.
        conversion_version: String,
    },
}

/// Independent data can originate from a human approval or qualified loader.
#[derive(Debug, Deserialize, Serialize)]
#[serde(untagged)]
pub enum ImportSource {
    /// The same source types available in Run check.
    Human(ReferenceSource),
    /// Benchmark provenance is accepted only from the independent owner.
    Loader(LoaderSource),
}

/// Expected task entry for one prepared session in the selected scope.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlannedTaskInput {
    /// Session assigned to this prepared attempt by its qualified launcher.
    pub session_id: String,
    /// Complete entry object expected at the application's task boundary.
    pub input: serde_json::Map<String, serde_json::Value>,
}

/// Planned input preparation or explicit binding to an actual observation.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum ReferencePlacement {
    /// Freeze data for one planned subject before its execution.
    Planned {
        /// Actual plan slot or study locator.
        slot: String,
        /// Exact task-entry object fixed by a qualified, independently authorized launcher.
        /// A slot without an actual entry stays frozen until a qualified attempt is available.
        #[serde(skip_serializing_if = "Option::is_none")]
        task_input: Option<PlannedTaskInput>,
    },
    /// Bind independently approved data to an already captured subject.
    Subject {
        /// Actual event.
        subject: EventRef,
        /// Current binding on which the operator based this decision.
        #[serde(deserialize_with = "required_nullable")]
        expected_input: Option<RuleInputRef>,
        /// Explicit applicability confirmation for the actual event.
        confirm_applicability: bool,
        /// Explicitly preserve the existing input as a historical revision.
        #[serde(default)]
        replace_existing: bool,
    },
}

/// Freeze independent data without selecting a previously unselected subject.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ImportReference {
    /// Exact approved revision and its independent parameter declaration.
    pub rule: RuleRef,
    /// Actual registered source within the approved rule's scope.
    pub scope: String,
    /// Authorized ordered text slots.
    pub texts: Vec<String>,
    /// Retained independent source.
    pub source: ImportSource,
    /// Planned or already observed use of the reference.
    pub placement: ReferencePlacement,
    /// Exact retry identity.
    pub request_id: Uuid,
}

/// Frozen data and its actual subject binding, if one was requested.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ImportedReference {
    /// Approved immutable data revision.
    pub data: RuleInputDataRef,
    /// Applicable reference for the real subject, when supplied.
    pub input: Option<RuleInputRef>,
}
