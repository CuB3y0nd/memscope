//! Owner-only records for a selected recall and its independent input.

use memscope_protocol::{CheckResult, EventRef, JournalPosition};
use memscope_spec::{EvaluationStep, SatisfactionRequest};
use serde::{Deserialize, Serialize};

/// One independent input approved by the local Journal owner.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InputApproval {
    /// Actual parameter in the compiled declaration.
    pub parameter: String,
    /// Complete independently supplied collection. An empty array is explicit.
    pub texts: Vec<String>,
    /// Frozen material and exact location verified by the approver.
    pub provenance: InputProvenance,
}

/// Source material from outside the observed Target output.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InputProvenance {
    /// Description or identity of the independent authority or artifact.
    pub source: String,
    /// Exact location of the approved strings in that artifact.
    pub location: String,
    /// Lowercase SHA-256 of the original material.
    pub sha256: String,
}

/// Exact subject and approved independent input for a private recall check.
pub struct RecallSelection {
    /// Active immutable rule binding.
    pub rule_id: String,
    /// Registered source and original recall event.
    pub subject: EventRef,
    /// Inclusive committed Journal cut.
    pub through: JournalPosition,
    /// Independently approved data and its applicability, if available.
    pub input: Option<RecallInputBinding>,
    /// Independently verified evidence that the admitted response is complete.
    /// Absence leaves the collection unknown.
    pub coverage_basis: Option<String>,
}

/// The independent data revision selected for this observation.
pub struct RecallInputBinding {
    /// Input approval issued for the same rule.
    pub input_id: String,
    /// Reviewer's reason the data applies to this actual event.
    pub basis: String,
}

/// Private handoff from Core to the independent reviewer.
#[derive(Serialize)]
pub struct PreparedRecall {
    /// The logical check selected once for this binding and subject.
    pub check_id: String,
    /// Exact prepared request fingerprint, available while review is pending.
    pub request_sha256: Option<String>,
    /// The approved criterion and actual text. Keep within the evaluator boundary.
    pub request: Option<SatisfactionRequest>,
}

/// An explicit review by the owner of the independent evaluation.
///
/// A provider candidate cannot be consumed in this format without separately
/// deciding the exact predicate and recording the review basis.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct VerifiedJudgment {
    /// Fingerprint issued by Core for this selection, evidence and criterion.
    pub request_sha256: String,
    /// Independently confirmed truth, or null for an unresolved judgment.
    pub holds: Option<bool>,
    /// Original zero-based recall slots used as positive witnesses.
    pub witnesses: Vec<usize>,
    /// Independent review explaining why this judgment is sufficient or unknown.
    pub basis: String,
}

/// Immutable Check Result kept within the owner-only evaluation boundary.
pub type PrivateCheckResult = CheckResult<RecallCheckDetails>;

/// Independent evidence and judgment details limited to the owning evaluator.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecallCheckDetails {
    /// Approved independent input that applied, if available.
    pub input_id: Option<String>,
    /// Reviewed reason the input revision applies to this subject, if bound.
    pub applicability_basis: Option<String>,
    /// Reviewed reason the native response is complete, if established.
    pub coverage_basis: Option<String>,
    /// Decisive witnesses, skipped expressions, and evaluation budget gaps.
    pub evaluation_steps: Vec<EvaluationStep>,
    /// Verified judgment consumed by the rule, if one was required.
    pub judgment: Option<VerifiedJudgment>,
}
