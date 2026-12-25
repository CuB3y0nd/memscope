//! Resolve one immutable field using the same public proof as the Workbench.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::{ExperimentArm, ExperimentReport};
use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::InvestigationEvidenceKind as Kind;
use memscope_protocol::investigation::evidence::{ComparisonPart, Origin, Publication};
use serde_json::{Value, json};

use super::passages::Document;
use super::{EvidenceCut, Scope};
use crate::findings::parse_revision;
use crate::{Error, Journal};

impl Journal {
    /// Evidence selectors never accept raw event identities from a peer.
    /// An excerpt on a stored claim is a display anchor, not its proof of identity.
    pub(super) async fn recorded_field(
        &self,
        finding: &FindingRef,
        scope: &Scope,
        cut: EvidenceCut,
        field: Kind,
    ) -> Result<Option<Document>, Error> {
        if !scope.is_write_check {
            return Ok(None);
        }
        let result = &scope.result;
        let (event, slot, text, anchor) = match field {
            Kind::StoredMemory => {
                let body: Option<String> = sqlx::query_scalar(
                    "SELECT version.body FROM journal_events e
                     JOIN memory_version_content version ON version.source_id = e.source_id
                       AND version.version_id = e.observed_version_id AND version.position = e.position
                     WHERE e.source_id = $1 AND e.event_id = $2 AND e.position <= $3",
                )
                .bind(&result.subject.source_id)
                .bind(&result.subject.event_id)
                .bind(result.through.get())
                .fetch_optional(&self.pool)
                .await?
                .flatten();
                let Some(body) = body else { return Ok(None) };
                let review = self.current_review(finding).await?;
                let quote = review.and_then(|review| review.explanation.write_excerpt);
                (result.subject.clone(), None, body, quote)
            }
            Kind::SourceMessage => {
                let Some(review) = self.current_review(finding).await? else {
                    return Ok(None);
                };
                let Some((event, message, quote)) = review.source_message() else {
                    return Ok(None);
                };
                let slot = review
                    .explanation
                    .source_excerpt
                    .as_ref()
                    .map(|excerpt| excerpt.slot);
                (event.clone(), slot, message.into(), Some(quote.into()))
            }
            Kind::ModelUse => {
                let Some(position) = cut.model_use_position else {
                    return Ok(None);
                };
                let used: Option<(String, String, i64, String)> = sqlx::query_as(
                    "SELECT context.source_id, context.event_id, signal.memory_index::bigint,
                            fragment.value #>> '{injected,text}'
                     FROM finding_use_signals signal
                     JOIN current_reviewed_memory_writes review USING (finding_revision)
                     JOIN journal_events context ON context.position = signal.context_position
                     JOIN reviewable_model_requests request ON request.position = context.position
                     CROSS JOIN LATERAL (
                         SELECT context.observation #> '{payload,memories}' -> signal.memory_index::int AS value
                     ) fragment
                     WHERE signal.finding_revision = $1 AND context.position <= $2
                       AND signal.retrieval_position <= $2
                       AND context.position = $3
                       AND fragment.value #>> '{injected,status}' = 'available'
                       AND fragment.value #>> '{injected,text}' IS NOT NULL",
                )
                .bind(parse_revision(&finding.revision)?)
                .bind(cut.through.get())
                .bind(position)
                .fetch_optional(&self.pool)
                .await?;
                let Some((source_id, event_id, index, body)) = used else {
                    return Ok(None);
                };
                let slot = usize::try_from(index).map_err(|_| Error::InvalidEvidenceRequest)?;
                (
                    EventRef {
                        source_id,
                        event_id,
                    },
                    Some(slot),
                    body,
                    None,
                )
            }
        };
        let received_at: Option<String> = sqlx::query_scalar(
            "SELECT to_char(received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')
             FROM journal_events WHERE source_id=$1 AND event_id=$2 AND position <= $3",
        )
        .bind(&event.source_id)
        .bind(&event.event_id)
        .bind(cut.through.get())
        .fetch_optional(&self.pool)
        .await?;
        Ok(received_at.map(|received_at| Document {
            origin: Origin::Recording {
                field,
                event,
                slot,
                received_at,
            },
            text,
            anchor,
        }))
    }

    /// Check independent approval and quotation provenance on every use. The
    /// reviewer's private notes have no path into the investigation.
    async fn current_review(
        &self,
        finding: &FindingRef,
    ) -> Result<Option<crate::checks::finding_explanation::ReviewEvidence>, Error> {
        let (_, current, review) = self
            .finding_review(&self.read_token, &finding.id, &finding.revision)
            .await?;
        if !current {
            return Err(Error::NotFound);
        }
        Ok(review)
    }

    /// Project a public verdict, or one explicitly released field from it.
    pub(super) async fn published_field(
        &self,
        finding: &FindingRef,
        result: &Publication,
    ) -> Result<Option<Document>, Error> {
        let (origin, text) = match result {
            Publication::Review => {
                let Some(review) = self.current_review(finding).await? else {
                    return Ok(None);
                };
                let explanation = review.explanation;
                let mut text = explanation.reason;
                if let Some(source) = explanation.source_excerpt {
                    text.push_str("\nSource excerpt: ");
                    text.push_str(&source.text);
                }
                if let Some(memory) = explanation.write_excerpt {
                    text.push_str("\nStored memory excerpt: ");
                    text.push_str(&memory);
                }
                (Origin::Review, text)
            }
            Publication::Comparison { revision, part } => {
                let Some(report) = self.published_comparison(finding, revision).await? else {
                    return Ok(None);
                };
                let Some(text) = comparison_text(&report, *part) else {
                    return Ok(None);
                };
                (
                    Origin::Comparison {
                        reference: report.reference,
                        part: *part,
                    },
                    text,
                )
            }
        };
        Ok(Some(Document {
            origin,
            text,
            anchor: None,
        }))
    }
}

/// Publish outcomes from both arms together so contrary evidence cannot
/// disappear when an intervention fails. Never expose a private check.
fn decisions(arm: &ExperimentArm) -> Value {
    json!({
        "state":arm.state.actual,
        "affected_task":arm.behavior.actual,
        "normal_task":arm.regression.as_ref().map(|check|check.actual),
        "capture_gaps":arm.capture_gaps.len(),
    })
}

/// Select a single named field. The verdict is readable even when the owner
/// declined to publish the answers or memory text.
fn comparison_text(report: &ExperimentReport, part: ComparisonPart) -> Option<String> {
    use ComparisonPart as Part;
    let approved = report.recovery.as_ref();
    let text = match part {
        Part::Outcome => {
            return Some(
                json!({
                    "outcome":report.outcome,
                    "goal":report.goal,
                    "original":report.control.as_ref().map(decisions),
                    "with_change":report.treatment.as_ref().map(decisions),
                })
                .to_string(),
            );
        }
        Part::OriginalMemory => &approved?.original_memory,
        Part::ReplacementMemory => &approved?.replacement_memory,
        Part::AffectedTask => &approved?.affected.task,
        Part::OriginalAnswer => &approved?.affected.original,
        Part::CorrectedAnswer => &approved?.affected.corrected,
        Part::NormalTask => &approved?.normal.task,
        Part::NormalOriginalAnswer => &approved?.normal.original,
        Part::NormalCorrectedAnswer => &approved?.normal.corrected,
    };
    Some(text.clone())
}
