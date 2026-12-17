//! Validate explicitly published explanations against the original direct evidence.

use memscope_protocol::{Finding, FindingExplanation, Observation};
use sqlx::{PgConnection, types::Json};

use super::{administration::valid_text, mutation};

/// Bound excerpts so initial Finding reads remain small.
const MAX_EXCERPT_BYTES: usize = 512;
const MAX_REASON_BYTES: usize = 1024;

fn unique_excerpt(text: &str, excerpt: &str) -> bool {
    valid_text(excerpt, MAX_EXCERPT_BYTES)
        && text
            .find(excerpt)
            .is_some_and(|first| text.rfind(excerpt) == Some(first))
}

/// Confirm that the explanation can only highlight locations in resolved inputs.
pub(super) fn matches(explanation: &FindingExplanation, input: &mutation::DirectInputs) -> bool {
    valid_text(&explanation.reason, MAX_REASON_BYTES)
        && explanation
            .write_excerpt
            .as_ref()
            .is_none_or(|excerpt| unique_excerpt(&input.claim, excerpt))
        && explanation.source_excerpt.as_ref().is_none_or(|excerpt| {
            input
                .slots
                .get(excerpt.slot)
                .is_some_and(|slot| unique_excerpt(slot, &excerpt.text))
        })
}

/// Recheck body availability before exposing archived review text to a reader.
pub(crate) async fn readable(
    tx: &mut PgConnection,
    finding: &Finding,
    explanation: Option<FindingExplanation>,
) -> Result<Option<FindingExplanation>, sqlx::Error> {
    let Some(explanation) = explanation else {
        return Ok(None);
    };
    let through = finding.through.get();
    let event = sqlx::query_scalar::<_, Json<Observation>>(
        "SELECT observation FROM journal_events
         WHERE source_id = $1 AND event_id = $2 AND position <= $3",
    )
    .bind(&finding.subject.source_id)
    .bind(&finding.subject.event_id)
    .bind(through)
    .fetch_optional(&mut *tx)
    .await?;
    let Some(Json(event)) = event else {
        return Ok(None);
    };
    let input = mutation::read(tx, &finding.subject, through, &event).await?;
    Ok(Some(explanation).filter(|explanation| {
        input
            .as_ref()
            .is_some_and(|input| matches(explanation, input))
    }))
}

#[cfg(test)]
mod tests {
    use memscope_protocol::SourceExcerpt;

    use super::*;

    #[test]
    fn published_highlights_require_exact_unambiguous_claim_and_source_text() {
        let operands = mutation::DirectInputs {
            claim: "The user is planning a vacation".into(),
            slots: vec![
                "assistant: A vacation is an option\nuser: I am considering a vacation".into(),
            ],
        };
        let mut explanation = FindingExplanation {
            reason: "The write strengthened the user's intent.".into(),
            write_excerpt: Some("planning a vacation".into()),
            source_excerpt: Some(SourceExcerpt {
                slot: 0,
                text: "considering a vacation".into(),
            }),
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
}
