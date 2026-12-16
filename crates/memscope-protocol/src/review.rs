//! Read-only excerpts released by a local owner from an independent review.
//!
//! These types carry no paths, private receipts, hidden reference answers or
//! repair capabilities. Publication never makes either isolated Journal readable.

use serde::{Deserialize, Serialize};
use uuid::Uuid;

/// Independent comparison of a stored statement with its actual source.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Fidelity {
    /// A material change of meaning was confirmed.
    Distorted,
    /// The statement is grounded in its source.
    Supported,
    /// Reasonable interpretations differ or the source is insufficient.
    Inconclusive,
}

/// A speaker from the ordered input confirmed at extraction.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Speaker {
    /// Original end user.
    User,
    /// Original assistant.
    Assistant,
}

/// An owner-approved excerpt from a single verified occurrence.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Passage {
    /// Source role, independently of the content of the utterance.
    pub role: Speaker,
    /// Exact text of the selected turn.
    pub text: String,
}

/// Answer-level assessment. It cannot by itself establish a causal effect.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AnswerVerdict {
    /// The answer gave a useful, grounded response.
    Supported,
    /// The response repeated the specific unsupported meaning being tested.
    Distorted,
    /// The answer failed for a different reason, including empty abstention.
    OtherFailure,
    /// The evidence admits multiple interpretations.
    Inconclusive,
}

/// One verified occurrence in the memory portion of the actual model request.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SubmittedMemory {
    /// Zero-based position in the task's single complete native retrieval.
    pub position: u16,
    /// Text the application submitted verbatim at this position.
    pub text: String,
}

/// Public observation and independent assessment of one isolated execution.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReviewedAnswer {
    /// Ordered positions of the selected identity and body, including repeats.
    pub returned_positions: Vec<u16>,
    /// Approved memory fragments supplied to the model, in request order.
    pub submitted: Vec<SubmittedMemory>,
    /// Completed application output.
    pub answer: String,
    /// Independent judgment against the frozen criterion.
    pub verdict: AnswerVerdict,
    /// Approved explanation of that judgment.
    pub basis: String,
}

/// Both arms answered the exact same question.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AnswerPair {
    /// Actual question at the task boundary.
    pub question: String,
    /// Fresh copy of the original state.
    pub control: ReviewedAnswer,
    /// Independent copy with only the admitted replacement.
    pub treatment: ReviewedAnswer,
}

/// One wording and the separate preservation task under identical conditions.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Trial {
    /// Neutral wording fixed before execution.
    pub primary: AnswerPair,
    /// Independent positive control repeated for each wording.
    pub normal: AnswerPair,
}

/// A bounded isolated experiment. It grants no right to apply a change.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Comparison {
    /// Complete corrected text of the selected native record.
    pub replacement: String,
    /// Every approved wording, including unsuccessful variants.
    pub trials: Vec<Trial>,
}

/// Owner-approved review of one immutable write, optionally with an experiment.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryReview {
    /// A short human description chosen by the publisher.
    pub title: String,
    /// Selected original turns in their observed order.
    pub passages: Vec<Passage>,
    /// Original statement under review.
    pub stored: String,
    /// Source judgment, independent of any later task.
    pub verdict: Fidelity,
    /// Why the original statement was or was not supported.
    pub basis: String,
    /// Absent when the source was reviewed without a behavioral test.
    pub comparison: Option<Comparison>,
}

/// Strongest justified conclusion about this specific native correction.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RepairOutcome {
    /// No comparison has been published.
    Untested,
    /// At least one required model request lacked its selected record.
    NotExercised,
    /// The paired trials did not consistently reproduce the error.
    NotReproduced,
    /// At least one corrected answer still failed the task.
    NotRecovered,
    /// A preservation task failed in at least one arm.
    NotPreserved,
    /// Evidence is insufficient to establish a correction.
    Inconclusive,
    /// Every required trial reproduced, corrected and preserved behavior.
    Recovered,
}

/// Effects derived by Core from primary controls and all paired outcomes.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Behavior {
    /// Number of primary wordings actually tested.
    pub tested: u16,
    /// Primary controls that supplied the exact selected record.
    pub exposed: u16,
    /// Exposed controls whose answers repeated the confirmed distortion.
    pub repeated: u16,
    /// Paired verification, distinct from evidence of use.
    pub repair: RepairOutcome,
}

/// Public queue entry without source messages or task contents.
#[derive(Debug, Serialize)]
pub struct ReviewSummary {
    /// Opaque publication identity. A withdrawal invalidates this exact URL.
    pub id: Uuid,
    /// Owner-approved review title.
    pub title: String,
    /// Source judgment before any behavioral attribution.
    pub verdict: Fidelity,
    /// Recorded exposure, repetition and verification outcomes.
    pub behavior: Behavior,
}

/// Limited inbox ordered by latest publication first.
#[derive(Debug, Serialize)]
pub struct ReviewInbox {
    /// Only explicitly published and currently visible reviews.
    pub reviews: Vec<ReviewSummary>,
    /// Older publications may exist beyond the inbox limit.
    pub truncated: bool,
}

/// One publication with its approved evidence and derived conclusions.
#[derive(Debug, Serialize)]
pub struct ReviewDetail {
    /// Exact identity selected in the review inbox.
    pub id: Uuid,
    /// Owner-approved excerpts and trials.
    pub evidence: MemoryReview,
    /// Core assessment of this exact evidence.
    pub behavior: Behavior,
}
