//! Show the actual authorized evidence without storing work or sending text for review.

use memscope_protocol::check::{CheckEvidenceSlot, CheckPreview, SemanticRequest};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::observation::{ObservationEvent, TaskOutcome};

use super::{Assessment, CheckError, Evidence, QualifiedCheck, source_fidelity};
use crate::checks::administration::position;

/// Preview excerpts are independently bounded. This never truncates a review request.
const EXCERPT_BYTES: usize = 512;
/// Bound total disclosure even for a large inventory or recall.
const PREVIEW_BYTES: usize = 4096;

impl QualifiedCheck<'_> {
    /// Report review demand in text bytes, distinct from any eventual provider usage.
    pub(crate) fn preview(&self) -> Result<CheckPreview, CheckError> {
        self.project(PREVIEW_BYTES, EXCERPT_BYTES)
    }

    /// Only an already qualified, size-bounded write may expose its full operands.
    /// A reviewer must never decide from the shorter preview at a later cutoff.
    pub(in crate::checks) fn write_review(&self) -> Result<CheckPreview, CheckError> {
        if self.write().is_none() || self.requests().len() != 1 {
            return Err(CheckError::InvalidJudgment);
        }
        self.project(super::MAX_REVIEW_BYTES, super::MAX_REVIEW_BYTES)
    }

    /// Project the same ordered evidence slots for previews and admitted reviews.
    fn project(&self, total: usize, per_slot: usize) -> Result<CheckPreview, CheckError> {
        let subject = self.scope.subject;
        let mut evidence = Vec::new();
        let mut remaining = total;
        let mut append = |event: &EventRef, role: &str, slot: usize, text: &str| {
            let end = text.floor_char_boundary(remaining.min(per_slot).min(text.len()));
            remaining -= end;
            evidence.push(CheckEvidenceSlot {
                event: event.clone(),
                role: role.to_owned(),
                slot,
                bytes: text.len(),
                text: (end > 0 || text.is_empty()).then(|| text[..end].to_owned()),
                truncated: end < text.len(),
            });
        };
        match &self.evidence {
            Evidence::Write(input) => {
                append(subject, "Stored memory", 0, &input.claim);
                for (slot, item) in input.slots.iter().enumerate() {
                    append(
                        &input.extraction,
                        source_fidelity::label(item.role),
                        slot,
                        &item.text,
                    );
                }
            }
            Evidence::Answer(text) => append(subject, "Task output", 0, text),
            Evidence::Completion(outcome) => {
                let text = match outcome {
                    TaskOutcome::Completed => "completed",
                    TaskOutcome::Cancelled => "cancelled",
                    TaskOutcome::Failed => "failed",
                };
                append(subject, "Task outcome", 0, text);
            }
            Evidence::Transition(change) => {
                let notice = EventRef {
                    source_id: change.notice_source.clone(),
                    event_id: change.notice_event.clone(),
                };
                let (role, slot) =
                    if let (Some(earlier), Some(body)) = (&change.earlier_event, &change.before) {
                        append(
                            &EventRef {
                                source_id: subject.source_id.clone(),
                                event_id: earlier.clone(),
                            },
                            "Previous version",
                            0,
                            body,
                        );
                        ("Updated memory", 1)
                    } else if change.retirement {
                        ("Stored memory", 0)
                    } else {
                        ("Initial memory", 0)
                    };
                append(subject, role, slot, &change.after);
                append(&notice, "Change notice", slot + 1, &change.notice);
            }
            Evidence::State(texts) => {
                if let ObservationEvent::StateObserved {
                    members: Some(members),
                    ..
                } = &self.scope.observation.payload
                {
                    for (slot, (event_id, text)) in members.iter().zip(texts).enumerate() {
                        let event = EventRef {
                            source_id: subject.source_id.clone(),
                            event_id: event_id.clone(),
                        };
                        append(&event, "Snapshot member", slot, text);
                    }
                }
            }
            Evidence::RepairRecords(records) => {
                if let ObservationEvent::StateObserved {
                    members: Some(members),
                    ..
                } = &self.scope.observation.payload
                {
                    for record in records {
                        if let Some(event_id) = members.get(record.slot) {
                            let event = EventRef {
                                source_id: subject.source_id.clone(),
                                event_id: event_id.clone(),
                            };
                            append(&event, "Stored memory", record.slot, &record.text);
                        }
                    }
                }
            }
            Evidence::Recall(texts) | Evidence::Context(texts) => {
                let role = if self.recall_complete() {
                    "Recall hit"
                } else {
                    "Injected memory"
                };
                for (slot, text) in texts.iter().enumerate() {
                    append(subject, role, slot, text);
                }
            }
            Evidence::Missing(_) | Evidence::NotApplicable => {}
        }
        let gaps = match &self.assessment {
            Assessment::Inconclusive(gaps) => gaps.clone(),
            Assessment::NotApplicable => {
                vec!["This observation is outside the selected check.".to_owned()]
            }
            _ => Vec::new(),
        };
        Ok(CheckPreview {
            subject: subject.clone(),
            through: position(self.scope.through)?,
            review_bytes: self
                .requests()
                .iter()
                .map(SemanticRequest::text_bytes)
                .sum(),
            requests: self.requests().len(),
            evidence,
            gaps,
        })
    }
}
