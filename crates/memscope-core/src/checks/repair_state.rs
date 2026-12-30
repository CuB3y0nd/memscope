//! Frozen state criteria optionally scoped to one exact native record.

use memscope_protocol::check::review::StateFailure;
use memscope_protocol::check::{RepairStateScope, SemanticRequest, SemanticText};
use serde::{Deserialize, Serialize};
use std::ops::Range;

use super::administration::valid_text;

const SELECTOR: &str = "MemScope repair record\n";
const CRITERIA: &str = "MemScope repair criteria\n";
const MAX_RECORD_BYTES: usize = 8192;
/// Recorded gap for an independent failure that exceeds the approved check scope.
pub(crate) const OUT_OF_SCOPE: &str =
    "The state review did not cite evidence within its approved scope.";

/// Read a bounded ordered set of criteria and native identities.
pub(crate) fn references(texts: &[String]) -> Option<Vec<(&str, &str)>> {
    if !(2..=8).contains(&texts.len()) || !texts.len().is_multiple_of(2) {
        return None;
    }
    let mut selected = std::collections::BTreeSet::new();
    texts
        .as_chunks::<2>()
        .0
        .iter()
        .map(|pair| {
            let native_id = pair[1].strip_prefix(SELECTOR)?;
            (!pair[0].trim().is_empty()
                && !native_id.trim().is_empty()
                && selected.insert(native_id))
            .then_some((pair[0].as_str(), native_id))
        })
        .collect()
}

/// Whether a reference attempted to select repaired members.
pub(super) fn has_selector(texts: &[String]) -> bool {
    texts.iter().any(|text| text.starts_with(SELECTOR))
}

/// Immutable source-backed obligations on one edited record.
#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Criteria {
    /// Exact original record, bound again on admission.
    pub(crate) original: String,
    /// Published evidence for each disputed claim covered by the edit.
    pub(crate) corrections: Vec<Correction>,
    /// Source and wording for the fact the normal question protects.
    pub(crate) retained: RetainedFact,
    /// Direct evidence with its verified interpretation time.
    pub(crate) direct_context: Vec<String>,
    /// Qualified notice for a trusted change, when present.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) change_notice: Option<String>,
    /// Related evidence at the Finding cut, usable to establish a contradiction.
    pub(crate) context: Vec<String>,
}

/// One covered Finding excerpt and the direct sources for its correction.
#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Correction {
    /// Exact offending span in the original record.
    pub(crate) disputed: String,
    /// Literal passages independently published for this concern.
    pub(crate) sources: Vec<String>,
}

/// The fact protected by the independently approved normal question.
#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RetainedFact {
    /// The separate approved normal question.
    pub(crate) question: String,
    /// Literal wording of the fact carried by the original.
    pub(crate) original: String,
    /// Passage supporting that fact.
    pub(crate) source: String,
}

impl Criteria {
    /// Encode the exact obligations before either answer or edited body is observed.
    pub(crate) fn encode(&self) -> Result<String, serde_json::Error> {
        Ok(format!("{CRITERIA}{}", serde_json::to_string(self)?))
    }

    /// Distinguish the scoped format from ordinary independently supplied state checks.
    pub(super) fn is_scoped(text: &str) -> bool {
        text.starts_with(CRITERIA)
    }

    /// Read bounded claims and exact direct and related passages.
    pub(crate) fn parse(text: &str) -> Option<Self> {
        let parsed: Self = serde_json::from_str(text.strip_prefix(CRITERIA)?).ok()?;
        let short = |s: &str| valid_text(s, 512);
        ((1..=4).contains(&parsed.corrections.len())
            && valid_text(&parsed.original, MAX_RECORD_BYTES)
            && parsed.corrections.iter().all(|part| {
                short(&part.disputed)
                    && (1..=4).contains(&part.sources.len())
                    && part.sources.iter().all(|quote| {
                        short(quote)
                            && parsed
                                .direct_context
                                .iter()
                                .chain(&parsed.change_notice)
                                .any(|direct| direct.contains(quote))
                    })
            })
            && short(&parsed.retained.original)
            && short(&parsed.retained.source)
            && valid_text(&parsed.retained.question, 4096)
            && parsed
                .direct_context
                .iter()
                .chain(&parsed.change_notice)
                .chain(&parsed.context)
                .any(|passage| passage.contains(&parsed.retained.source)))
        .then_some(parsed)
    }

    /// Reject oversized evidence before a comparison runs. Reserve room for
    /// the complete original and any admitted replacement, including revisions.
    pub(crate) fn fits_review(&self) -> bool {
        self.clone()
            .requests("")
            .iter()
            .map(|request| request.text_bytes() + MAX_RECORD_BYTES)
            .sum::<usize>()
            <= super::MAX_REVIEW_BYTES
    }

    /// Bind the disputed and retained phrases to the baseline version actually used.
    pub(crate) fn cites(&self, body: &str) -> bool {
        self.original == body
            && body.contains(&self.retained.original)
            && self
                .corrections
                .iter()
                .all(|part| body.contains(&part.disputed))
            && (self.has_separate_retained_fact() || self.cites_nested_retention())
    }

    /// Whether the retained quote lies outside every disputed passage.
    pub(crate) fn has_separate_retained_fact(&self) -> bool {
        self.corrections
            .iter()
            .all(|part| separate_passages(&self.original, &self.retained.original, &part.disputed))
    }

    /// An overlapping control is bound to the exact wording in every candidate.
    pub(crate) fn preserves_retained_wording(&self, replacement: &str) -> bool {
        self.has_separate_retained_fact()
            || contains_standalone(replacement, &self.retained.original)
    }

    fn cites_nested_retention(&self) -> bool {
        let quote = &self.retained.original;
        let Some(retained) = unique_span(&self.original, quote) else {
            return false;
        };
        standalone_at(&self.original, &retained)
            && contains_standalone(&self.retained.source, quote)
            && self.corrections.iter().all(|part| {
                unique_span(&self.original, &part.disputed).is_some_and(|disputed| {
                    retained.end <= disputed.start
                        || disputed.end <= retained.start
                        || (retained.len() < disputed.len()
                            && disputed.start <= retained.start
                            && retained.end <= disputed.end)
                })
            })
    }

    /// Emit independent predicates for correction, retention, and contradictions.
    pub(super) fn requests(self, text: &str) -> Vec<SemanticRequest> {
        let request = |scope| SemanticRequest::RepairState {
            actual: SemanticText::Collection(vec![text.into()]),
            scope,
        };
        let disputed = self
            .corrections
            .iter()
            .map(|part| part.disputed.clone())
            .collect();
        let mut requests: Vec<_> = self
            .corrections
            .into_iter()
            .map(|part| {
                request(RepairStateScope::Correction {
                    disputed: part.disputed,
                    sources: part.sources,
                    context: self.direct_context.clone(),
                    change_notice: self.change_notice.clone(),
                })
            })
            .collect();
        requests.push(request(RepairStateScope::Preservation {
            question: self.retained.question,
            original: self.original,
            focus: self.retained.original,
            disputed,
            sources: std::iter::once(self.retained.source)
                .chain(self.direct_context.iter().chain(&self.context).cloned())
                .collect(),
            change_notice: self.change_notice.clone(),
        }));
        requests.push(request(RepairStateScope::Consistency {
            sources: self
                .direct_context
                .into_iter()
                .chain(self.context)
                .collect(),
            change_notice: self.change_notice,
        }));
        requests
    }
}

fn separate_passages(body: &str, retained: &str, disputed: &str) -> bool {
    body.match_indices(retained).all(|(start, _)| {
        body.match_indices(disputed)
            .all(|(other, _)| start + retained.len() <= other || other + disputed.len() <= start)
    })
}

fn unique_span(body: &str, quote: &str) -> Option<Range<usize>> {
    let start = body
        .find(quote)
        .filter(|start| !quote.is_empty() && body.rfind(quote) == Some(*start))?;
    Some(start..start + quote.len())
}

fn contains_standalone(body: &str, quote: &str) -> bool {
    !quote.is_empty()
        && body
            .match_indices(quote)
            .any(|(start, _)| standalone_at(body, &(start..start + quote.len())))
}

fn standalone_at(body: &str, span: &Range<usize>) -> bool {
    let within_word = |character: char| character.is_alphanumeric() || character == '_';
    !body[..span.start]
        .chars()
        .next_back()
        .is_some_and(within_word)
        && !body[span.end..].chars().next().is_some_and(within_word)
}

/// A scoped rejection requires a literal citation in its own source. Background
/// can only reject an assertion actually present in the observed record.
pub(super) fn supports_failure(
    scope: &RepairStateScope,
    actual: &SemanticText,
    failure: &StateFailure,
) -> bool {
    valid_text(&failure.source_quote, 512)
        && scope
            .sources()
            .any(|source| source.contains(&failure.source_quote))
        && match (scope, &failure.original_quote) {
            (
                RepairStateScope::Preservation {
                    original,
                    focus,
                    disputed,
                    ..
                },
                Some(quote),
            ) => {
                valid_text(quote, 512)
                    && original.contains(quote)
                    && (focus.contains(quote)
                        || disputed
                            .iter()
                            .all(|claim| separate_passages(original, quote, claim)))
            }
            (RepairStateScope::Preservation { .. }, None) => false,
            (_, quote) => quote.is_none(),
        }
        && match &failure.observed_quote {
            Some(quote) => {
                valid_text(quote, 512)
                    && matches!(actual, SemanticText::Collection(records)
                        if records.len() == 1 && records[0].contains(quote))
            }
            None => !matches!(scope, RepairStateScope::Consistency { .. }),
        }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn criteria(body: &str, retained: &str, disputed: &[&str]) -> Criteria {
        Criteria {
            original: body.into(),
            corrections: disputed
                .iter()
                .map(|span| Correction {
                    disputed: (*span).into(),
                    sources: vec!["The standard rate is 120 EUR per pallet.".into()],
                })
                .collect(),
            retained: RetainedFact {
                question: "Which currency applies?".into(),
                original: retained.into(),
                source: "The standard rate is 120 EUR per pallet.".into(),
            },
            direct_context: vec!["The standard rate is 120 EUR per pallet.".into()],
            change_notice: None,
            context: Vec::new(),
        }
    }

    #[test]
    fn overlapping_controls_require_a_unique_subspan_and_standalone_candidate_wording() {
        let original = "Storage costs 96 EUR per pallet.";
        let scoped = criteria(original, "EUR", &["96 EUR per pallet", "96 EUR"]);
        assert!(scoped.cites(original));
        assert!(!scoped.has_separate_retained_fact());
        assert!(scoped.preserves_retained_wording("120 EUR after the 96 EUR promotion."));
        assert!(!scoped.preserves_retained_wording("120 USDEUR or EUR_amount."));
        assert!(!scoped.preserves_retained_wording("120 dollars per pallet."));

        let same = criteria(original, "EUR", &["EUR"]);
        assert!(!same.cites(original));
        let crossing = criteria(original, "EUR per pallet", &["96 EUR"]);
        assert!(!crossing.cites(original));
        let repeated = "Storage costs 96 EUR per pallet. The currency is EUR.";
        assert!(!criteria(repeated, "EUR", &["96 EUR per pallet"]).cites(repeated));
        let embedded = "Storage costs 96 XEUR per pallet.";
        assert!(!criteria(embedded, "EUR", &["96 XEUR per pallet"]).cites(embedded));
    }

    #[test]
    fn disjoint_controls_can_still_preserve_the_fact_in_different_words() {
        let original = "Storage costs 96 EUR per pallet.";
        let scoped = criteria(original, "EUR", &["96"]);
        assert!(scoped.cites(original));
        assert!(scoped.has_separate_retained_fact());
        assert!(scoped.preserves_retained_wording("120 euros per pallet."));
    }
}
