//! Resolve one immutable field using the same public proof as the Workbench.

mod model_use;
mod repair_companion;

use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::{ExperimentArm, ExperimentReport};
use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::evidence::{
    ComparisonPart, LinkedEvidenceKind as Kind, Origin, Publication,
};
use serde_json::{Value, json};

use super::passages::Document;
use super::{EvidenceCut, Scope};
use crate::evidence::extraction::{self, InputRole};
use crate::{Error, Journal};

/// Exact owner and ordered slot of one selected field.
type RecordedField = (EventRef, Option<usize>, String);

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
        let mut source_time = None;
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
                let quote = self
                    .published_explanation(finding)
                    .await?
                    .and_then(|explanation| explanation.write_excerpt);
                (result.subject.clone(), None, body, quote)
            }
            Kind::SourceMessage | Kind::PreviousMemory | Kind::OriginalNotice
                if scope.is_state_check =>
            {
                let state = self
                    .finding_review(&self.read_token, &finding.id, &finding.revision)
                    .await?;
                let Some(transition) = state.transition.filter(|_| state.current) else {
                    return Ok(None);
                };
                let (source, key, notice) = match field {
                    Kind::SourceMessage => (
                        transition.notice.source_id,
                        transition.notice.event_id,
                        true,
                    ),
                    Kind::OriginalNotice => {
                        let Some(original) = transition.original_notice else {
                            return Ok(None);
                        };
                        (original.source_id, original.event_id, true)
                    }
                    _ => {
                        let Some(prior) = transition.prior_version_id else {
                            return Ok(None);
                        };
                        (result.subject.source_id.clone(), prior, false)
                    }
                };
                let recorded: Option<(String, String)> = sqlx::query_as(
                    "SELECT e.event_id, e.observation #>> '{payload,input,text}'
                       FROM trusted_change_notices notice
                       JOIN journal_events e ON e.position = notice.position
                      WHERE $4 AND e.source_id = $1 AND e.event_id = $2 AND e.position <= $3
                        AND notice.text IS NOT NULL
                     UNION ALL
                     SELECT e.event_id, v.body
                       FROM memory_version_content v JOIN journal_events e ON e.position = v.position
                      WHERE NOT $4 AND v.source_id = $1 AND v.version_id = $2 AND e.position <= $3
                        AND v.body IS NOT NULL",
                )
                .bind(&source)
                .bind(key)
                .bind(result.through.get())
                .bind(notice)
                .fetch_optional(&self.pool)
                .await?;
                let Some((event_id, text)) = recorded else {
                    return Ok(None);
                };
                (
                    EventRef {
                        source_id: source,
                        event_id,
                    },
                    None,
                    text,
                    None,
                )
            }
            Kind::PreviousMemory | Kind::OriginalNotice => return Ok(None),
            Kind::RepairCompanionMemory | Kind::RepairCompanionSource => return Ok(None),
            Kind::SourceMessage => {
                let Some(review) = self.current_review(finding).await? else {
                    return Ok(None);
                };
                let Some((event, message, quote)) = review.source_message() else {
                    return Ok(None);
                };
                let slot = review
                    .explanation
                    .source_excerpts
                    .first()
                    .map(|excerpt| excerpt.slot);
                let mut connection = self.pool.acquire().await?;
                source_time = review
                    .source_time(&mut connection, result.through.get())
                    .await?
                    .map(Box::new);
                (event.clone(), slot, message.into(), Some(quote.into()))
            }
            Kind::ModelUse
            | Kind::RecallSlot
            | Kind::TaskInput
            | Kind::TaskModelRequest
            | Kind::TaskAnswer => {
                let Some((event, slot, text)) = self.used_field(finding, cut, field).await? else {
                    return Ok(None);
                };
                (event, slot, text, None)
            }
            Kind::ExtractionSummary
            | Kind::ExtractionRecentMessages
            | Kind::ExtractionRecentMemories
            | Kind::ExtractionExistingMemories
            | Kind::ExtractionConversation
            | Kind::ExtractionDate => {
                let role = match field {
                    Kind::ExtractionSummary => InputRole::Summary,
                    Kind::ExtractionRecentMessages => InputRole::RecentMessages,
                    Kind::ExtractionRecentMemories => InputRole::RecentMemories,
                    Kind::ExtractionExistingMemories => InputRole::ExistingMemories,
                    Kind::ExtractionConversation => InputRole::Conversation,
                    Kind::ExtractionDate => InputRole::ObservationDate,
                    _ => unreachable!(),
                };
                let mut connection = self.pool.acquire().await?;
                let Some(evidence) =
                    extraction::for_write(&mut connection, &result.subject, result.through.get())
                        .await?
                else {
                    return Ok(None);
                };
                let Some((index, input)) = evidence
                    .slots
                    .into_iter()
                    .enumerate()
                    .find(|(_, input)| input.role == role)
                else {
                    return Ok(None);
                };
                (evidence.extraction, Some(index), input.text, None)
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
            source_time,
        }))
    }

    /// Check independent approval and quotation provenance on every use. The
    /// reviewer's private notes have no path into the investigation.
    async fn current_review(
        &self,
        finding: &FindingRef,
    ) -> Result<Option<crate::checks::finding_explanation::ReviewEvidence>, Error> {
        let detail = self
            .finding_review(&self.read_token, &finding.id, &finding.revision)
            .await?;
        if !detail.current {
            return Err(Error::NotFound);
        }
        Ok(detail.review)
    }

    async fn published_explanation(
        &self,
        finding: &FindingRef,
    ) -> Result<Option<memscope_protocol::finding::FindingExplanation>, Error> {
        let mut detail = self
            .finding_review(&self.read_token, &finding.id, &finding.revision)
            .await?;
        if !detail.current {
            return Err(Error::NotFound);
        }
        Ok(detail.take_explanation())
    }

    /// Project a public verdict, or one explicitly released field from it.
    pub(super) async fn published_field(
        &self,
        finding: &FindingRef,
        result: &Publication,
    ) -> Result<Option<Document>, Error> {
        let (origin, text) = match result {
            Publication::Review => {
                let Some(explanation) = self.published_explanation(finding).await? else {
                    return Ok(None);
                };
                let mut text = explanation.reason;
                for source in explanation.source_excerpts {
                    text.push_str("\nSource excerpt: ");
                    text.push_str(&source.text);
                }
                if let Some(memory) = explanation.write_excerpt {
                    text.push_str("\nStored memory excerpt: ");
                    text.push_str(&memory);
                }
                use std::fmt::Write as _;
                for (index, concern) in explanation.concerns.iter().enumerate() {
                    let _ = write!(
                        text,
                        "\nConcern {}: {}. {}\nStored wording: {}\nOriginal wording: {}",
                        index + 1,
                        concern.headline,
                        concern.reason,
                        concern.write_excerpt,
                        concern.source_excerpt.text
                    );
                    if let Some(gap) = &concern.evidence_needed {
                        let _ = write!(text, " Evidence needed: {gap}");
                    }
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
            source_time: None,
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
