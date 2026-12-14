//! Shared documents for static source analysis and authorized rule management.

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::{CheckMode, RuleRef};

/// Editor buffer to check or format with the canonical compiler.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceDocument {
    /// Client-side version of the submitted document. The server echoes this value.
    pub version: u32,
    /// Exact UTF-8 source to analyze.
    pub source: String,
}

/// The compiler contract that produced the returned analysis.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceEnvironment {
    /// MemSpec grammar and type system version.
    pub language: String,
    /// Observation types understood by this compiler.
    pub observation_types: u32,
    /// Primitive signatures and semantics available to the source.
    pub primitives: u32,
}

/// Positioned failure against the original UTF-8 bytes.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceDiagnostic {
    /// Stable diagnostic code.
    pub code: String,
    /// Description of the compiler error.
    pub message: String,
    /// One-based human-readable line.
    pub line: usize,
    /// One-based Unicode column.
    pub column: usize,
    /// Inclusive start byte.
    pub start: usize,
    /// Exclusive end byte, equal to start for an insertion point.
    pub end: usize,
}

/// Static information for one declaration the operator can consider binding.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceDeclaration {
    /// Declaration name from the parsed file.
    pub name: String,
    /// Observation type in the source language.
    pub subject: String,
    /// Named independent input, if declared.
    pub parameter: Option<String>,
    /// Scope of the registered source required by this declaration.
    pub source_kind: Option<String>,
    /// Whether the current evaluator can approve this declaration.
    pub available: bool,
    /// Whether the current evaluator can admit this declaration automatically.
    pub continuous: bool,
    /// Whether approval must attest that the scope genuinely requires the facts.
    pub requires_fact_supply: bool,
}

/// Static analysis of one immutable buffer. No evaluations are registered.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceAnalysis {
    /// Version received in the request.
    pub version: u32,
    /// Lowercase SHA-256 of the received source bytes.
    pub digest: String,
    /// Environment actually used to analyze the source.
    pub environment: SourceEnvironment,
    /// Compiled declarations, empty when compilation fails.
    pub declarations: Vec<SourceDeclaration>,
    /// First positioned compiler error, when present.
    pub diagnostic: Option<SourceDiagnostic>,
    /// Formatted buffer when requested and accepted by the formatter.
    pub formatted: Option<String>,
}

/// Exact revision of an editable specification.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RuleDraftRef {
    /// Opaque identity assigned to the draft by Core.
    pub id: Uuid,
    /// Positive decimal revision.
    pub revision: String,
}

/// Binding choices submitted for independent review of a public rule.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProposedBinding {
    /// Declaration resolved from the submitted source.
    pub declaration: String,
    /// Registered source whose observations the rule can check.
    pub source_id: String,
    /// Independent reason for applying the rule in this scope.
    pub basis: String,
    /// Subject admission policy selected by the reviewer.
    pub mode: CheckMode,
    /// Accept an approved personal statement as a reference where permitted.
    pub attestation_allowed: bool,
    /// Accept an independently approved empty reference where permitted.
    pub empty_reference_allowed: bool,
    /// Approval affirms that the checked scope genuinely requires these facts.
    pub fact_supply_verified: bool,
}

/// Save a buffer or freeze it with one reviewed binding proposal.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SaveRuleDraft {
    /// Stable identifier for recovering the same submission after interruption.
    pub request_id: Uuid,
    /// Current draft revision, or none when starting a new draft.
    pub expected: Option<RuleDraftRef>,
    /// Exact active approval that the proposal would replace.
    pub replaces: Option<RuleRef>,
    /// Operator-facing title used to find the draft later.
    pub title: String,
    /// Exact text to retain, including invalid source in a plain draft.
    pub source: String,
    /// If supplied, Core must validate that this proposal can be reviewed.
    pub binding: Option<ProposedBinding>,
}

/// Proof of which proposed source and binding the operator reviewed.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApproveRuleDraft {
    /// Exact saved proposal revision.
    pub draft: RuleDraftRef,
    /// Exact approval being replaced, or none for a new binding.
    pub replaces: Option<RuleRef>,
    /// SHA-256 of the reviewed source.
    pub source_digest: String,
    /// SHA-256 of the reviewed binding choices.
    pub binding_digest: String,
}

/// Retained specification and approval context for the editor.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RuleDraft {
    /// Saved draft revision.
    pub draft: RuleDraftRef,
    /// Operator-facing name.
    pub title: String,
    /// Exact saved source.
    pub source: String,
    /// Static analysis of the saved source.
    pub analysis: SourceAnalysis,
    /// Exact active revision used to start this edit.
    pub replaces: Option<RuleRef>,
    /// Frozen binding choices, when the draft is ready for approval.
    pub binding: Option<ProposedBinding>,
    /// Digest of those choices, when present.
    pub binding_digest: Option<String>,
    /// Approved RuleRef if this draft already produced one.
    pub approval: Option<RuleRef>,
}

/// Saved item in the rule editor's draft list.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RuleDraftSummary {
    /// Exact current draft revision.
    pub draft: RuleDraftRef,
    /// Maintainer-facing draft label.
    pub title: String,
}

/// Registered candidate source for an authorized binding.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BindingSource {
    /// Actual registered source identity.
    pub id: String,
    /// Actual source role enforced by Core.
    pub kind: String,
}

/// Resources available for managing public rules on this Journal.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RuleManagement {
    /// Latest open drafts for the authorized operator.
    pub drafts: Vec<RuleDraftSummary>,
    /// Registered sources available to the authorized operator.
    pub sources: Vec<BindingSource>,
}

/// Values needed to revise an exact public approval.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManagedRule {
    /// Approved rule and the criterion declarations it references.
    pub source: String,
    /// Binding values approved with that source.
    pub binding: ProposedBinding,
    /// Static analysis of the exact approved source.
    pub analysis: SourceAnalysis,
}
