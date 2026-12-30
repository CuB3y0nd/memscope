//! Evidence-bound review decisions shared by authorized reviewers and owner commands.

use serde::{Deserialize, Serialize};

use crate::finding::{FindingExplanation, StateGap};

/// The original write judgment that the current operator may review.
/// Its complete ordered operands are returned in the preparation's preview.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WriteReview {
    /// Binds a submission to the exact question, inputs, observation and cutoff.
    pub request_sha256: String,
    /// A supporting judgment must cite a position on this side of the question.
    pub support: WriteSupport,
}

/// Which ordered operand witnesses a positive answer.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum WriteSupport {
    /// At least one input must substantiate the stored claim.
    Source,
    /// A custom criterion asks whether the observed claim itself meets it.
    StoredMemory,
}

/// An independently verified batch for an exact pending request.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct VerifiedCheck {
    /// Fingerprint returned by the authorized preparation.
    pub request_sha256: String,
    /// Decisions in the frozen request order.
    pub decisions: Vec<VerifiedDecision>,
    /// Additional text explicitly approved for readers of a public write violation.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub publication: Option<FindingExplanation>,
    /// A candidate public citation for an inconclusive edited-state check.
    /// Core must bind it to the approved, actually observed replacement.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub state_gap: Option<StateGap>,
    /// Short candidate annotation on a failed recorded answer.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub answer_gap: Option<AnswerGap>,
}

/// What the independent reviewer found wrong in an exact answer passage.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AnswerIssue {
    /// The verified source does not establish the claim.
    UnsupportedClaim,
    /// The claim conflicts with the verified source.
    Contradiction,
    /// The answer drops a material qualification of the source.
    MissingQualification,
}

/// A review suggestion whose quotations must be verified before display.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AnswerGap {
    /// The kind of issue the reviewer observed.
    pub kind: AnswerIssue,
    /// Verbatim text from the actual answer.
    pub excerpt: String,
    /// Optional wording within the excerpt to look for in actual model input.
    pub input_cue: Option<String>,
}

/// Verified evidence sufficiency of one semantic predicate.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct VerifiedDecision {
    /// True, false or unresolved after independent review.
    #[serde(deserialize_with = "Option::deserialize")]
    pub holds: Option<bool>,
    /// Actual evidence positions used to establish positive support.
    pub witnesses: Vec<usize>,
    /// The verifier's independent reason and evidence basis.
    pub basis: String,
    /// Literal evidence for a failed scoped state obligation.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub state_failure: Option<StateFailure>,
}

/// A scoped failure cites the approved condition. A contradiction also cites
/// the exact claim made in the observed memory.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StateFailure {
    /// Relevant literal excerpt from the obligation's approved sources.
    pub source_quote: String,
    /// Literal conflicting text. Omit only for an absent required fact.
    pub observed_quote: Option<String>,
    /// Exact prior wording of a protected fact, required only for preservation.
    pub original_quote: Option<String>,
}
