//! Validate explicitly published explanations against the original direct evidence.

use std::collections::BTreeSet;

use memscope_protocol::check::review::VerifiedCheck;
use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::{
    ConversationHighlight, Finding, FindingEvidence, FindingExcerpt, FindingExplanation,
};
use sha2::{Digest, Sha256};
use sqlx::PgConnection;

use crate::checks::administration::valid_text;
use crate::checks::qualification::context::UsageEvidence;
use crate::evidence::extraction::{self, WriteEvidence};

/// Bound excerpts so initial Finding reads remain small.
const MAX_EXCERPT_BYTES: usize = 512;
const MAX_REASON_BYTES: usize = 1024;
/// Characters kept on each side of a highlight in the initial Finding read.
const EXCERPT_CONTEXT: usize = 100;
/// Allow a complete short user message in the Finding summary.
const USER_MESSAGE_CONTEXT: usize = 200;

fn unique_excerpt(text: &str, excerpt: &str) -> bool {
    valid_text(excerpt, MAX_EXCERPT_BYTES)
        && text
            .find(excerpt)
            .is_some_and(|first| text.rfind(excerpt) == Some(first))
}

/// Confirm that the explanation can only highlight locations in resolved inputs.
pub(super) fn matches(explanation: &FindingExplanation, input: &WriteEvidence) -> bool {
    valid_text(&explanation.reason, MAX_REASON_BYTES)
        && explanation
            .write_excerpt
            .as_ref()
            .is_none_or(|excerpt| unique_excerpt(&input.claim, excerpt))
        && explanation.source_excerpt.as_ref().is_none_or(|excerpt| {
            input
                .source_text(excerpt.slot)
                .is_some_and(|slot| unique_excerpt(slot, &excerpt.text))
        })
}

/// Use an explicit publication, or retain the first failed reviewer's public basis.
pub(crate) fn from_review(review: VerifiedCheck) -> Option<FindingExplanation> {
    let VerifiedCheck {
        publication,
        decisions,
        ..
    } = review;
    publication.or_else(|| {
        let decision = decisions
            .iter()
            .find(|decision| decision.holds == Some(false))?;
        Some(FindingExplanation {
            reason: decision.basis.clone(),
            write_excerpt: None,
            source_excerpt: None,
            usage: None,
        })
    })
}

fn matches_usage_reason(explanation: &FindingExplanation) -> bool {
    valid_text(&explanation.reason, MAX_REASON_BYTES)
        && explanation.write_excerpt.is_none()
        && explanation.source_excerpt.is_none()
}

/// Accept only literal selections from the exact request and submitted memories.
pub(crate) fn matches_usage(explanation: &FindingExplanation, usage: &UsageEvidence<'_>) -> bool {
    matches_usage_reason(explanation)
        && explanation.usage.as_ref().is_none_or(|publication| {
            publication
                .request_excerpt
                .as_ref()
                .is_none_or(|excerpt| unique_excerpt(&usage.question, excerpt))
                && {
                    let mut slots = BTreeSet::new();
                    publication.memory_excerpts.iter().all(|excerpt| {
                        slots.insert(excerpt.slot)
                            && usage
                                .memories
                                .get(excerpt.slot)
                                .is_some_and(|memory| unique_excerpt(memory, &excerpt.text))
                    })
                }
        })
}

/// Approved publication and any write evidence behind its optional excerpts.
pub(crate) struct ReviewEvidence {
    /// The exact text approved for publication by the reviewer.
    pub(crate) explanation: FindingExplanation,
    input: Option<WriteEvidence>,
}

/// Locate an exact user passage. Labels on another input (including a date
/// or a retrieved memory) never establish what the user said in this turn.
pub(super) fn source_turn<'a>(
    input: &'a WriteEvidence,
    explanation: &FindingExplanation,
) -> Option<&'a str> {
    let excerpt = explanation.source_excerpt.as_ref()?;
    let body = input.conversation(excerpt.slot)?;
    let start = body.find(&excerpt.text)?;
    user_turn(body, start, start + excerpt.text.len())
}

impl ReviewEvidence {
    /// Exact user message and approved selection, if the review located one.
    pub(crate) fn source_message(&self) -> Option<(&EventRef, &str, &str)> {
        let input = self.input.as_ref()?;
        let excerpt = self.explanation.source_excerpt.as_ref()?;
        let message = source_turn(input, &self.explanation)?;
        Some((&input.extraction, message, &excerpt.text))
    }

    /// Build the small write comparison when this Finding has one.
    pub(crate) fn excerpts(self) -> Option<FindingEvidence> {
        let input = self.input?;
        let selected = self
            .explanation
            .source_excerpt
            .as_ref()
            .and_then(|excerpt| {
                let body = input.conversation(excerpt.slot)?;
                let start = body.find(&excerpt.text)?;
                Some((body, start, excerpt.text.as_str()))
            });
        let source = selected.and_then(|(body, start, text)| {
            quote(
                user_turn(body, start, start + text.len())?,
                text,
                USER_MESSAGE_CONTEXT,
            )
        });
        let memory = self
            .explanation
            .write_excerpt
            .as_deref()
            .and_then(|text| quote(&input.claim, text, EXCERPT_CONTEXT));
        Some(FindingEvidence {
            source,
            memory,
            conversation: selected.map(|(body, start, text)| ConversationHighlight {
                sha256: Sha256::digest(body.as_bytes())
                    .iter()
                    .map(|byte| format!("{byte:02x}"))
                    .collect(),
                byte_length: body.len(),
                start: body[..start].encode_utf16().count(),
                text: text.into(),
            }),
            extraction: input.extraction,
        })
    }
}

/// Bound the quote inside the one original user message containing the selection.
fn user_turn(body: &str, selection_start: usize, selection_end: usize) -> Option<&str> {
    let mut position = 0;
    let mut start = 0;
    let mut end = body.len();
    let mut user = false;
    for line in body.split_inclusive('\n') {
        let offset = position;
        position += line.len();
        let Some((role, _)) = line.split_once(": ") else {
            continue;
        };
        if !matches!(role, "user" | "assistant" | "system" | "developer" | "tool") {
            continue;
        }
        if offset > selection_start {
            end = offset;
            break;
        }
        user = role == "user";
        start = offset + role.len() + 2;
    }
    let text = body[start..end].trim_end_matches(['\r', '\n']);
    (user && start <= selection_start && selection_end <= start + text.len()).then_some(text)
}

/// Keep the entire short record and clip long context at Unicode boundaries.
fn quote(body: &str, selection: &str, context: usize) -> Option<FindingExcerpt> {
    let (before, after) = body.split_once(selection)?;
    let (start, end) = if before.chars().count() + after.chars().count() <= 2 * context {
        (0, after.len())
    } else {
        (
            before
                .char_indices()
                .rev()
                .nth(context.saturating_sub(1))
                .map_or(0, |(index, _)| index),
            after
                .char_indices()
                .nth(context)
                .map_or(after.len(), |(index, _)| index),
        )
    };
    Some(FindingExcerpt {
        before: before[start..].into(),
        highlight: selection.into(),
        after: after[..end].into(),
        earlier: start > 0,
        later: end < after.len(),
    })
}

/// Recheck body availability before exposing archived review text to a reader.
pub(crate) async fn readable(
    tx: &mut PgConnection,
    finding: &Finding,
    explanation: Option<FindingExplanation>,
) -> Result<Option<ReviewEvidence>, sqlx::Error> {
    let Some(explanation) = explanation else {
        return Ok(None);
    };
    if finding.subject_kind == "context_use" {
        return Ok(
            matches_usage_reason(&explanation).then_some(ReviewEvidence {
                explanation,
                input: None,
            }),
        );
    }
    let input = extraction::for_write(tx, &finding.subject, finding.through.get()).await?;
    Ok(input
        .filter(|input| matches(&explanation, input))
        .map(|input| ReviewEvidence {
            explanation,
            input: Some(input),
        }))
}

#[cfg(test)]
mod tests {
    use crate::evidence::extraction::{InputRole, InputSlot};
    use memscope_protocol::finding::{SourceExcerpt, UsagePublication};

    use super::*;

    #[test]
    fn published_highlights_require_exact_unambiguous_claim_and_source_text() {
        let operands = WriteEvidence {
            extraction: EventRef {
                source_id: "source".into(),
                event_id: "extract".into(),
            },
            claim: "The user is planning a vacation".into(),
            slots: vec![InputSlot {
                role: InputRole::Conversation,
                text: "assistant: A vacation is an option\nuser: I am considering a vacation"
                    .into(),
            }],
        };
        let mut explanation = FindingExplanation {
            reason: "The write strengthened the user's intent.".into(),
            write_excerpt: Some("planning a vacation".into()),
            source_excerpt: Some(SourceExcerpt {
                slot: 0,
                text: "considering a vacation".into(),
            }),
            usage: None,
        };
        assert!(matches(&explanation, &operands));
        explanation.write_excerpt = Some("vacation already booked".into());
        assert!(!matches(&explanation, &operands));
        explanation.write_excerpt = None;
        explanation.source_excerpt = Some(SourceExcerpt {
            slot: 0,
            text: "vacation".into(),
        });
        assert!(!matches(&explanation, &operands));
        explanation.source_excerpt = Some(SourceExcerpt {
            slot: 1,
            text: "considering a vacation".into(),
        });
        assert!(!matches(&explanation, &operands));
        assert!(!unique_excerpt("aaaa", "aaa"));
    }

    #[test]
    fn usage_highlights_match_only_the_exact_request_and_submitted_slots() {
        let operands = UsageEvidence {
            question: "List every required North approval address.".into(),
            recalls: Vec::new(),
            memories: vec!["badge-admin@company.com"],
            actual: String::new(),
        };
        let mut explanation = FindingExplanation {
            reason: "The mandatory approval memory was recalled but not submitted.".into(),
            write_excerpt: None,
            source_excerpt: None,
            usage: Some(UsagePublication {
                request_excerpt: Some("every required North approval".into()),
                memory_excerpts: vec![SourceExcerpt {
                    slot: 0,
                    text: "badge-admin".into(),
                }],
            }),
        };
        assert!(matches_usage(&explanation, &operands));
        explanation.usage.as_mut().unwrap().request_excerpt = Some("missing request".into());
        assert!(!matches_usage(&explanation, &operands));
        explanation.usage.as_mut().unwrap().request_excerpt =
            Some("every required North approval".into());
        explanation
            .usage
            .as_mut()
            .unwrap()
            .memory_excerpts
            .push(SourceExcerpt {
                slot: 0,
                text: "badge-admin".into(),
            });
        assert!(!matches_usage(&explanation, &operands));
    }

    #[test]
    fn excerpts_preserve_the_exact_selection_and_clip_on_character_boundaries() {
        let body = "早前的记录。正在考虑。之后再决定。";
        let excerpt = quote(body, "考虑", 3).expect("exact match");
        assert_eq!(excerpt.before, "。正在");
        assert_eq!(excerpt.highlight, "考虑");
        assert_eq!(excerpt.after, "。之后");
        assert!(excerpt.earlier && excerpt.later);

        let complete = quote(body, "考虑", 100).expect("exact match");
        assert_eq!(format!("{}考虑{}", complete.before, complete.after), body);
        assert!(!complete.earlier && !complete.later);
    }

    #[test]
    fn short_source_quotes_keep_only_the_complete_user_turn() {
        let body = "assistant: Any plans?\nuser: I'm considering a trip soon.\nI have not booked it.\nassistant: Sounds great.";
        let start = body.find("considering").expect("selection");
        let turn = user_turn(body, start, start + "considering".len()).expect("user turn");
        let excerpt = quote(turn, "considering", USER_MESSAGE_CONTEXT).expect("exact match");
        assert_eq!(excerpt.before, "I'm ");
        assert_eq!(excerpt.after, " a trip soon.\nI have not booked it.");
        assert!(!excerpt.earlier && !excerpt.later);
        let assistant = body.find("Any plans?").expect("assistant text");
        assert!(user_turn(body, assistant, assistant + 10).is_none());
    }
}
