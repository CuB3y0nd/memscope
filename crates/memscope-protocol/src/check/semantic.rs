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
        /// Stable name of the approved criterion.
        criterion_name: String,
        /// Exact text of the approved criterion.
        criterion: String,
    },
    /// One scoped obligation on the exact record being repaired.
    RepairState {
        /// The independently observed body in this copy's state.
        actual: SemanticText,
        /// The authorized question and the passages it may rely on.
        scope: RepairStateScope,
    },
}

/// Independent obligations on a repair. Background can substantiate a
/// contradiction without becoming a fact that the edited record must repeat.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "role", rename_all = "snake_case", deny_unknown_fields)]
pub enum RepairStateScope {
    /// Correct the specific disputed claim, including its material qualifiers.
    Correction {
        /// Exact wording that the Finding flagged.
        disputed: String,
        /// Approved passages that establish the affected fact.
        sources: Vec<String>,
        /// Time and interpretation context from these same direct records.
        context: Vec<String>,
        /// Verified notice that governs an authorized revision.
        #[serde(skip_serializing_if = "Option::is_none")]
        change_notice: Option<String>,
    },
    /// Preserve the separate fact carried by the original edited record.
    Preservation {
        /// The approved normal question identifies the retained fact.
        question: String,
        /// Exact record before the edit.
        original: String,
        /// Literal wording that supports the normal question.
        focus: String,
        /// Disputed claims covered by this repair.
        disputed: Vec<String>,
        /// Direct or related sources that support facts also in the old record.
        sources: Vec<String>,
        /// Verified notice defining which prior facts changed.
        #[serde(skip_serializing_if = "Option::is_none")]
        change_notice: Option<String>,
    },
    /// Check an assertion actually made by the record against verified sources.
    Consistency {
        /// Direct and related passages that can substantiate a contradiction.
        sources: Vec<String>,
        /// Verified notice governing the facts it changes.
        #[serde(skip_serializing_if = "Option::is_none")]
        change_notice: Option<String>,
    },
}

impl RepairStateScope {
    /// Exact text a reviewer may cite as the basis for a failure.
    pub fn sources(&self) -> impl Iterator<Item = &str> {
        let (sources, change_notice) = match self {
            Self::Correction { sources, .. } => (sources, None),
            Self::Preservation {
                sources,
                change_notice,
                ..
            }
            | Self::Consistency {
                sources,
                change_notice,
            } => (sources, change_notice.as_deref()),
        };
        sources.iter().map(String::as_str).chain(change_notice)
    }

    fn bytes(&self) -> usize {
        self.sources().map(str::len).sum::<usize>()
            + match self {
                Self::Correction {
                    disputed,
                    context,
                    change_notice,
                    ..
                } => {
                    disputed.len()
                        + context.iter().map(String::len).sum::<usize>()
                        + change_notice.as_ref().map_or(0, String::len)
                }
                Self::Preservation {
                    question,
                    original,
                    focus,
                    disputed,
                    ..
                } => {
                    question.len()
                        + original.len()
                        + focus.len()
                        + disputed.iter().map(String::len).sum::<usize>()
                }
                Self::Consistency { .. } => 0,
            }
    }
}

impl SemanticRequest {
    /// Return the actual evidence whose positions a judgment can reference.
    #[must_use]
    pub fn actual(&self) -> &SemanticText {
        match self {
            Self::Entails { premises, .. } => premises,
            Self::Satisfies { actual, .. } | Self::RepairState { actual, .. } => actual,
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
                Self::RepairState { scope, .. } => scope.bytes(),
            }
    }
}
