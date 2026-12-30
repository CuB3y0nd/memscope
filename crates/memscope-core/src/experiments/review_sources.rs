//! Bound the independent repair reference to the write and its recorded task.

mod answer;
pub use answer::AnswerSource;

use memscope_protocol::evidence::{ContentField, EventRef};
use memscope_protocol::finding::FindingRef;
use memscope_protocol::observation::BusinessTime;
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, postgres::PgPoolOptions};

use super::{ExperimentError, current_finding};
use crate::Journal;
use crate::checks::finding_explanation::{time::original_time, user_turn};
use crate::checks::{repair_answer, repair_state, trusted_transition};
use crate::evidence::extraction::{self, InputRole, WriteEvidence};
use crate::findings::{ReviewedFinding, parse_revision};

const PRIMARY_BYTES: usize = 8 * 1024;
const RELATED_BYTES: usize = 2 * 1024;

/// An exact message and its extraction slot, for the owner-side reviewer.
#[derive(Serialize)]
pub struct RepairSource {
    /// Immutable extraction that owns the quoted input.
    pub(crate) extraction: EventRef,
    field: ContentField,
    /// Byte position of the user message within that input field.
    pub(crate) offset: usize,
    /// Complete user message within the allowed evidence limit.
    pub(crate) text: String,
    /// Business time established from the message's original task.
    pub(crate) time: Option<BusinessTime>,
    extractor_day: Option<String>,
}

/// The cited original and bounded supporting user messages.
#[derive(Serialize)]
pub struct RepairSources {
    primary: RepairSource,
    related: Vec<RepairSource>,
}

impl RepairSources {
    /// Render owner-only direct and related source for a bounded review.
    pub(super) fn review_basis(&self) -> String {
        std::iter::once(&self.primary)
            .chain(&self.related)
            .map(RepairSource::review_text)
            .collect::<Vec<_>>()
            .join("\n\n")
    }
}

/// Resolve references under the existing owner grant for a current, prepared
/// Finding. Read only the original extraction and sources of exact versions
/// actually submitted in its task. No native lookup or global text search.
///
/// # Errors
/// Rejects unapproved work or unavailable primary evidence. An oversized
/// primary is an explicit review limit, rather than a truncated source.
pub async fn repair_sources(
    origin: &str,
    finding: &FindingRef,
) -> Result<RepairSources, ExperimentError> {
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect(origin)
        .await?;
    let mut tx = pool.begin().await?;
    let revision = parse_revision(&finding.revision)?;
    let (_, result, _, _) = current_finding(&mut tx, &finding.id, revision).await?;
    let prepared: bool = sqlx::query_scalar(
        "SELECT EXISTS (SELECT FROM finding_investigations
                         WHERE finding_revision = $1 AND interrupted_at IS NULL)",
    )
    .bind(revision)
    .fetch_one(&mut *tx)
    .await?;
    if !prepared {
        return Err(ExperimentError::NotFound);
    }
    let detail = Journal::finding_at(&mut tx, &finding.id, revision).await?;
    let review = detail.review.ok_or(ExperimentError::NotFound)?;
    let sources = for_review(&mut tx, &review, result.through.get()).await?;
    tx.commit().await?;
    Ok(sources)
}

pub(super) async fn for_review(
    tx: &mut PgConnection,
    review: &crate::checks::finding_explanation::ReviewEvidence,
    through: i64,
) -> Result<RepairSources, ExperimentError> {
    let input = review.extraction();
    let (field, offset, message) = review.selected_message().ok_or(ExperimentError::Invalid(
        "the reviewed original message is unavailable",
    ))?;
    if message.len() > PRIMARY_BYTES {
        return Err(ExperimentError::Invalid(
            "the original message exceeds the repair review limit",
        ));
    }
    let primary = message_source(tx, input, field, offset, message, through).await?;
    let mut related = Vec::new();
    let other = if field == ContentField::ExtractionNewMessages {
        InputRole::RecentMessages
    } else {
        InputRole::Conversation
    };
    for (index, slot) in input.slots.iter().enumerate() {
        if slot.role == other
            && let Some(source) = short_message(tx, input, index, through).await?
        {
            add_source(&primary, &mut related, source);
        }
    }
    for event in submitted_versions(tx, &input.extraction, through).await? {
        if let Some(source) = original_for_write(tx, &event, through).await?
            && source.extraction != input.extraction
        {
            add_source(&primary, &mut related, source);
        }
    }
    Ok(RepairSources { primary, related })
}

/// Resolve an already authorized write to one unambiguous, bounded user input.
pub(crate) async fn original_for_write(
    tx: &mut PgConnection,
    write: &EventRef,
    through: i64,
) -> Result<Option<RepairSource>, sqlx::Error> {
    let Some(input) = extraction::for_write(tx, write, through).await? else {
        return Ok(None);
    };
    let Some(index) = input
        .slots
        .iter()
        .position(|slot| slot.role == InputRole::Conversation)
    else {
        return Ok(None);
    };
    short_message(tx, &input, index, through).await
}

/// A submitted record tied to a live write with a qualified original input.
pub(super) struct BaselineWrite {
    pub(super) native_id: String,
    pub(super) write: EventRef,
}

/// Follow verified submitted hits back through the exact owner baseline.
///
/// The caller supplies the witness from recovery admission and identities
/// proven to have reached the model from its restored backend. A match
/// requires a readback from the same snapshot and an unmodified original
/// write in the registered native scope. Missing provenance leaves that
/// slot out of the result.
pub(super) async fn for_baseline_writes<'a>(
    tx: &mut PgConnection,
    baseline_readback: &EventRef,
    submitted: impl IntoIterator<Item = (&'a str, &'a str)>,
) -> Result<Vec<BaselineWrite>, sqlx::Error> {
    let (identities, bodies): (Vec<_>, Vec<_>) = submitted.into_iter().unzip();
    let matches = baseline_writes(tx, baseline_readback, &identities, &bodies).await?;
    let mut sources = Vec::new();
    for (native_id, event_id, through) in matches {
        let write = EventRef {
            source_id: baseline_readback.source_id.clone(),
            event_id,
        };
        if original_for_write(tx, &write, through).await?.is_some() {
            sources.push(BaselineWrite { native_id, write });
        }
    }
    Ok(sources)
}

async fn baseline_writes(
    tx: &mut PgConnection,
    baseline_readback: &EventRef,
    identities: &[&str],
    bodies: &[&str],
) -> Result<Vec<(String, String, i64)>, sqlx::Error> {
    sqlx::query_as(
        "WITH baseline AS (
             SELECT witness.source_id, witness.observation #> '{payload,snapshot}' AS snapshot,
                    (witness.observation #>> '{payload,snapshot,through}')::bigint AS cutoff,
                    backend.native_write_scope, backend.native_write_lifecycle
             FROM journal_events witness
             JOIN journal_sources backend ON backend.source_id = witness.source_id
                  AND backend.kind = 'backend'
             WHERE witness.source_id = $1 AND witness.event_id = $2
               AND witness.producer_id IS NULL
               AND witness.observation #>> '{payload,kind}' = 'state_observed'
               AND witness.observation #>> '{payload,snapshot,native_scope}' = backend.native_write_scope
         )
         SELECT input.native_id, write.event_id, baseline.cutoff
         FROM baseline
         CROSS JOIN unnest($3::text[], $4::text[]) WITH ORDINALITY input(native_id, body, rank)
         JOIN journal_events write ON write.source_id = baseline.source_id
              AND write.position <= baseline.cutoff
              AND write.observation #>> '{payload,kind}' = 'mutation'
              AND write.observation #>> '{payload,change}' = 'write'
              AND write.observation #>> '{payload,native_id}' = input.native_id
              AND write.observation #>> '{payload,native_write,native_scope}' = baseline.native_write_scope
              AND write.observation #>> '{payload,native_write,scope_lifecycle}' = baseline.native_write_lifecycle
         JOIN memory_version_content version ON version.source_id = write.source_id
              AND version.position = write.position AND version.body = input.body
         WHERE EXISTS (
             SELECT FROM journal_events readback
             JOIN memory_version_content state ON state.source_id = readback.source_id
                  AND state.position = readback.position
             WHERE readback.source_id = baseline.source_id
               AND readback.producer_id IS NULL AND readback.position > baseline.cutoff
               AND readback.observation #>> '{payload,kind}' = 'state_observed'
               AND readback.observation #> '{payload,snapshot}' = baseline.snapshot
               AND state.native_id = input.native_id AND state.body = input.body
         )
           AND NOT EXISTS (
             SELECT FROM journal_events changed
             WHERE changed.source_id = baseline.source_id
               AND changed.position > write.position AND changed.position <= baseline.cutoff
               AND changed.observation #>> '{payload,kind}' = 'mutation'
               AND changed.observation #>> '{payload,native_id}' = input.native_id
         )
         ORDER BY input.rank",
    )
    .bind(&baseline_readback.source_id)
    .bind(&baseline_readback.event_id)
    .bind(identities)
    .bind(bodies)
    .fetch_all(tx)
    .await
}

/// Source and stored wording independently selected for the normal question.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RetainedEvidence {
    /// Exact independent source passage supporting the normal answer.
    pub(super) source_quote: String,
    /// Exact wording in the recorded memory under repair.
    pub(super) memory_quote: String,
}

/// Exact published source wording independently selected for one correction.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct CorrectionEvidence {
    concern: usize,
    source_quotes: Vec<String>,
}

/// Build state obligations from the published Finding, the verified original
/// record, and the fact selected for the normal question. Related passages
/// can support a contradiction, but cannot add a required fact. The primary
/// answer review may narrow a highlighted span when its quote belongs to it.
pub(super) async fn state_criteria(
    tx: &mut PgConnection,
    mut detail: ReviewedFinding,
    keys: &[usize],
    selections: &[CorrectionEvidence],
    retained: (&RetainedEvidence, &str),
    answer: Option<&repair_answer::Criteria>,
) -> Result<Option<repair_state::Criteria>, ExperimentError> {
    let (retained, normal_task) = retained;
    let through = detail.finding.through.get();
    let (body, direct_context, context, change_notice) = if let Some(review) = &detail.review {
        let sources = for_review(tx, review, through).await?;
        (
            review.extraction().claim.clone(),
            vec![sources.primary.review_text()],
            sources
                .related
                .iter()
                .map(RepairSource::review_text)
                .collect(),
            None,
        )
    } else if detail.transition.is_some() {
        let Some(change) =
            trusted_transition(tx, &detail.finding.subject, through, detail.basis_position).await?
        else {
            return Ok(None);
        };
        let (previous, notice) = change.basis();
        let mut direct_context: Vec<String> = previous.into_iter().map(str::to_owned).collect();
        if detail.basis_position.is_some() {
            if let Some(original) =
                trusted_transition(tx, &detail.finding.subject, through, None).await?
            {
                direct_context.push(original.basis().1.to_owned());
            } else if let Some(original) =
                original_for_write(tx, &detail.finding.subject, through).await?
            {
                direct_context.push(original.review_text());
            }
        }
        (
            change.stored_text().to_owned(),
            direct_context,
            Vec::new(),
            Some(notice.to_owned()),
        )
    } else {
        return Ok(None);
    };
    let Some(explanation) = detail.take_explanation() else {
        return Ok(None);
    };
    let covered = if keys.is_empty() { &[0] } else { keys };
    if selections.len() != covered.len() {
        return Ok(None);
    }
    let mut corrections = Vec::new();
    for &key in covered {
        let Some(selection) = selections.iter().find(|selection| selection.concern == key) else {
            return Ok(None);
        };
        let (disputed, sources) = if key == 0 {
            let Some(disputed) = &explanation.write_excerpt else {
                return Ok(None);
            };
            (disputed, explanation.source_excerpts.as_slice())
        } else {
            let Some(concern) = explanation.concerns.get(key - 1) else {
                return Ok(None);
            };
            (
                &concern.write_excerpt,
                std::slice::from_ref(&concern.source_excerpt),
            )
        };
        if !selection
            .source_quotes
            .iter()
            .all(|quote| sources.iter().any(|source| source.text.contains(quote)))
        {
            return Ok(None);
        }
        corrections.push(repair_state::Correction {
            disputed: disputed_span(&body, disputed, answer.and_then(|c| c.memory_quote(key)))
                .to_owned(),
            sources: selection.source_quotes.clone(),
        });
    }
    let candidate = repair_state::Criteria {
        original: body.clone(),
        corrections,
        retained: repair_state::RetainedFact {
            question: normal_task.into(),
            original: retained.memory_quote.clone(),
            source: retained.source_quote.clone(),
        },
        direct_context,
        change_notice,
        context,
    };
    // The same parser and preimage check guard admission and later evaluation.
    Ok(
        repair_state::Criteria::parse(&candidate.encode()?).filter(|criteria| {
            criteria.cites(&body) && (answer.is_some() || criteria.has_separate_retained_fact())
        }),
    )
}

fn disputed_span<'a>(body: &str, published: &'a str, reviewed: Option<&'a str>) -> &'a str {
    reviewed
        .filter(|quote| {
            !quote.is_empty()
                && published.contains(quote)
                && body.contains(published)
                && body
                    .find(quote)
                    .is_some_and(|start| body.rfind(quote) == Some(start))
        })
        .unwrap_or(published)
}

impl RepairSource {
    pub(super) fn review_text(&self) -> String {
        let mut output = self.text.clone();
        if let Some(time) = &self.time {
            append_business_time(&mut output, time);
        }
        if let Some(day) = &self.extractor_day {
            output.push_str(&format!(
                "\nCalendar day supplied to this extraction: {day}"
            ));
        }
        output
    }
}

fn append_business_time(output: &mut String, time: &BusinessTime) {
    for (label, value) in [
        ("Verified original business date", &time.date),
        ("Verified original timestamp", &time.instant),
        ("Verified original timezone", &time.timezone),
    ] {
        if let Some(value) = value {
            output.push_str(&format!("\n{label}: {value}"));
        }
    }
}

/// A multiple-message or oversized passage is left to exact cited reads.
async fn short_message(
    tx: &mut PgConnection,
    input: &WriteEvidence,
    index: usize,
    through: i64,
) -> Result<Option<RepairSource>, sqlx::Error> {
    let Some((body, field)) = input.conversation(index) else {
        return Ok(None);
    };
    const USER: &str = "user: ";
    let Some(text) = body
        .strip_prefix(USER)
        .map(|v| v.trim_end_matches(['\r', '\n']))
    else {
        return Ok(None);
    };
    let offset = USER.len();
    if text.trim().is_empty()
        || text.len() > RELATED_BYTES
        || user_turn(body, offset, offset + text.len()) != Some((offset, text))
    {
        return Ok(None);
    }
    message_source(tx, input, field, offset, text, through)
        .await
        .map(Some)
}

async fn message_source(
    tx: &mut PgConnection,
    input: &WriteEvidence,
    field: ContentField,
    offset: usize,
    text: &str,
    through: i64,
) -> Result<RepairSource, sqlx::Error> {
    let historical = field == ContentField::ExtractionRecentMessages;
    let time = if historical {
        original_time(tx, &input.extraction, through, offset, text).await?
    } else {
        None
    };
    let extractor_day = (!historical)
        .then(|| {
            input
                .slots
                .iter()
                .find(|slot| slot.role == InputRole::ObservationDate)
        })
        .flatten()
        .map(|slot| slot.text.clone());
    Ok(RepairSource {
        extraction: input.extraction.clone(),
        field,
        offset,
        text: text.into(),
        time,
        extractor_day,
    })
}

/// Do not duplicate the same message at the same time in the review. Equal
/// wording observed on different business dates remains separate evidence.
fn add_source(primary: &RepairSource, sources: &mut Vec<RepairSource>, next: RepairSource) {
    fn date(source: &RepairSource) -> Option<&str> {
        source
            .time
            .as_ref()
            .and_then(|time| time.date.as_deref())
            .or(source.extractor_day.as_deref())
    }
    if !std::iter::once(primary).chain(sources.iter()).any(|other| {
        other.text == next.text
            && date(other) == date(&next)
            && other.time.as_ref().and_then(|time| time.instant.as_deref())
                == next.time.as_ref().and_then(|time| time.instant.as_deref())
            && other
                .time
                .as_ref()
                .and_then(|time| time.timezone.as_deref())
                == next.time.as_ref().and_then(|time| time.timezone.as_deref())
    }) {
        sources.push(next);
    }
}

/// Select only whole, version-verified fragments from the latest captured
/// submission preceding this extraction in the same run and storage source.
/// A session can contain other, untracked history. An individually verified
/// fragment is sufficient here because this read makes no claim of coverage.
async fn submitted_versions(
    tx: &mut PgConnection,
    extraction: &EventRef,
    through: i64,
) -> Result<Vec<EventRef>, sqlx::Error> {
    let events = sqlx::query_scalar::<_, String>(
        "WITH submission AS MATERIALIZED (
             SELECT context.position, context.observation
             FROM journal_events extraction
             JOIN journal_events context ON context.run_id = extraction.run_id
                AND context.session_id IS NOT DISTINCT FROM extraction.session_id
                AND context.position < extraction.position
             JOIN journal_sources execution ON execution.source_id = context.source_id
                AND execution.kind = 'execution' AND execution.complete_context_mapping
             WHERE extraction.source_id = $1 AND extraction.event_id = $2
               AND extraction.position <= $3
               AND context.observation #>> '{payload,kind}' = 'context_use'
             ORDER BY context.position DESC LIMIT 1
         )
         SELECT version.event_id
         FROM submission
         JOIN verified_context_recalls recall ON recall.context_position = submission.position
         JOIN journal_events version ON version.position = recall.write_position
            AND version.source_id = $1 AND version.position < recall.retrieval_position
         JOIN reviewable_model_requests request ON request.position = submission.position
         CROSS JOIN LATERAL (
             SELECT submission.observation #> '{payload,memories}' -> recall.memory_index::int AS fragment
         ) selected
         WHERE recall.retrieval_source_id = $1 AND recall.retrieval_position < submission.position
           AND submission.observation #>> '{payload,mapping_coverage}' IN ('complete', 'partial')
           AND jsonb_array_length(selected.fragment -> 'sources') = 1
           AND selected.fragment #>> '{injected,status}' = 'available'
           AND selected.fragment #>> '{injected,text}' = recall.recalled_text
           AND (SELECT count(*) FROM jsonb_array_elements(submission.observation #> '{payload,memories}') item
                WHERE item #>> '{injected,text}' = recall.recalled_text) = 1
           AND unique_message_index(request.body, recall.recalled_text) IS NOT NULL
         GROUP BY version.event_id ORDER BY min(recall.memory_index) LIMIT 2",
    )
    .bind(&extraction.source_id)
    .bind(&extraction.event_id)
    .bind(through)
    .fetch_all(tx)
    .await?;
    Ok(events
        .into_iter()
        .map(|event_id| EventRef {
            event_id,
            source_id: extraction.source_id.clone(),
        })
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use sqlx::PgPool;

    #[test]
    fn narrows_a_highlight_only_with_a_unique_reviewed_quote_inside_it() {
        let published = "96 EUR per pallet per month";
        let body = "Pallet storage costs 96 EUR per pallet per month.";
        assert_eq!(disputed_span(body, published, Some("96 EUR")), "96 EUR");
        assert_eq!(disputed_span(body, published, Some("costs 96")), published);
        assert_eq!(disputed_span(body, published, Some("120 EUR")), published);
        assert_eq!(disputed_span(body, published, None), published);
        let ambiguous = "Pallet storage costs 96 EUR per pallet per month. Listed value: 96 EUR.";
        assert_eq!(
            disputed_span(ambiguous, published, Some("96 EUR")),
            published
        );
        let missing_highlight = "Pallet storage costs 96 EUR per shipment.";
        assert_eq!(
            disputed_span(missing_highlight, published, Some("96 EUR")),
            published
        );
    }

    #[sqlx::test]
    #[ignore = "requires a disposable PostgreSQL server"]
    async fn baseline_provenance_excludes_other_sources_and_superseded_writes(pool: PgPool) {
        let mut tx = pool.begin().await.unwrap();
        sqlx::query(
            "INSERT INTO journal_sources (kind, source_id, native_write_scope, native_write_lifecycle)
             VALUES ('backend', 'origin', 'collection', 'deployment'),
                    ('execution', 'tasks', NULL, NULL)",
        )
        .execute(&mut *tx)
        .await
        .unwrap();

        let write = |native_id: &str, position: &str| {
            json!({"payload": {
                "kind": "mutation", "change": "write", "native_id": native_id,
                "native_write": {
                    "native_scope": "collection", "scope_lifecycle": "deployment",
                    "position": position
                }
            }})
        };
        let readback = |native_id: &str| {
            json!({"payload": {
                "kind": "state_observed", "native_id": native_id,
                "snapshot": {"native_scope": "collection", "through": "3"}
            }})
        };
        for (position, event, native_id, observation) in [
            (1, "current-write", "current", write("current", "1")),
            (2, "old-write", "old", write("old", "2")),
            (4, "readback", "current", readback("current")),
            (5, "old-readback", "old", readback("old")),
        ] {
            sqlx::query(
                "WITH event AS (
                     INSERT INTO journal_events (position, source_id, event_id, observation, observed_version_id)
                     VALUES ($1, 'origin', $2, $4, $2) RETURNING position
                 ), body AS (
                     INSERT INTO content_objects (byte_length, chunk_count, sha256, source_complete,
                         received_chunks, received_bytes, verified, memory_body)
                     VALUES (4, 1, encode(sha256('body'::bytea), 'hex'), true, 1, 4, true, 'body')
                     RETURNING content_id
                 ), owner AS (
                     INSERT INTO content_refs (source_id, event_id, field, content_id)
                     SELECT 'origin', $2, 'memory_body', body.content_id FROM body CROSS JOIN event
                 )
                 INSERT INTO memory_versions (source_id, version_id, position, native_id)
                 SELECT 'origin', $2, position, $3 FROM event",
            )
            .bind(i64::from(position))
            .bind(event)
            .bind(native_id)
            .bind(observation)
            .execute(&mut *tx)
            .await
            .unwrap();
        }
        sqlx::query(
            "INSERT INTO journal_events (position, source_id, event_id, observation)
             VALUES (3, 'origin', 'delete', $1)",
        )
        .bind(json!({"payload": {"kind": "mutation", "change": "delete", "native_id": "old"}}))
        .execute(&mut *tx)
        .await
        .unwrap();

        let mut witness = EventRef {
            source_id: "origin".into(),
            event_id: "readback".into(),
        };
        let identities = &["current", "old", "current"];
        let bodies = &["body", "body", "different"];
        let matched = baseline_writes(&mut tx, &witness, identities, bodies)
            .await
            .unwrap();
        assert_eq!(matched, [("current".into(), "current-write".into(), 3)]);

        witness.source_id = "tasks".into();
        assert!(
            baseline_writes(&mut tx, &witness, identities, bodies)
                .await
                .unwrap()
                .is_empty()
        );
    }
}
