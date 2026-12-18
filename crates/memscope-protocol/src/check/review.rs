//! Evidence-bound review decisions shared by authorized reviewers and owner commands.

use serde::{Deserialize, Serialize};

use crate::finding::FindingExplanation;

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
}
