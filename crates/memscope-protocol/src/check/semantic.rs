//! Authorized operands and decisions for independent text review.

use serde::{Deserialize, Serialize};

/// Complete authorized text, with collection positions preserved.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(untagged)]
pub enum SemanticText {
    /// One complete UTF-8 text.
    Text(String),
    /// Ordered text slots from one complete collection.
    Collection(Vec<String>),
}

impl SemanticText {
    /// Number of positions that a reviewer can cite.
    #[must_use]
    pub fn slots(&self) -> usize {
        match self {
            Self::Text(text) => usize::from(!text.is_empty()),
            Self::Collection(texts) => texts.len(),
        }
    }

    /// Whether a complete premise contains no information.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        match self {
            Self::Text(text) => text.is_empty(),
            Self::Collection(texts) => texts.is_empty(),
        }
    }

    /// Retained text bytes for this predicate's materialization budget.
    fn bytes(&self) -> usize {
        match self {
            Self::Text(text) => text.len(),
            Self::Collection(texts) => texts.iter().map(String::len).sum(),
        }
    }
}

/// Exact predicate awaiting independent evidence. The reviewer receives the admitted operands.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SemanticRequest {
    /// Fixed fact support, including the claim's qualifications.
    Entails {
        /// Actual complete premises in their original representation.
        premises: SemanticText,
        /// One concrete fact to check.
        claim: String,
    },
    /// An approved criterion and its independently bound reference.
    Satisfies {
        /// Actual complete response being assessed.
        actual: SemanticText,
        /// The approved independent text slots.
        evidence: Vec<String>,
        /// Name of the criterion within the fixed declaration.
        criterion_name: String,
        /// Exact text of the declared criterion.
        criterion: String,
    },
}

impl SemanticRequest {
    /// Return the actual evidence whose positions a judgment can reference.
    #[must_use]
    pub fn actual(&self) -> &SemanticText {
        match self {
            Self::Entails { premises, .. } => premises,
            Self::Satisfies { actual, .. } => actual,
        }
    }

    /// Count predicate text, excluding the fixed dispatch envelope.
    #[must_use]
    pub fn text_bytes(&self) -> usize {
        self.actual().bytes()
            + match self {
                Self::Entails { claim, .. } => claim.len(),
                Self::Satisfies {
                    evidence,
                    criterion_name,
                    criterion,
                    ..
                } => {
                    evidence.iter().map(String::len).sum::<usize>()
                        + criterion_name.len()
                        + criterion.len()
                }
            }
    }
}

/// A decision the host has independently verified for the exact predicate.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SemanticJudgment {
    /// Exact operand types, values, and applicable criterion.
    pub request: SemanticRequest,
    /// Verified support or violation. Null records unresolved evidence.
    pub holds: Option<bool>,
}
