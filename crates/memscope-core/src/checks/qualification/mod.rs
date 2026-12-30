//! Qualify one actual subject before deciding locally or asking for independent judgment.

mod context;
mod preview;
mod source_fidelity;
pub(crate) mod state_transition;

#[cfg(test)]
mod tests;

use std::borrow::Cow;
use std::collections::BTreeSet;

use memscope_protocol::check::{
    ApprovedReference, CheckInputRef, CheckMethod, CheckOutcome, CheckPreset, CheckQuestion,
    SemanticRequest, SemanticText,
};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::observation::{MutationKind, Observation, ObservationEvent, TaskOutcome};
use serde::Serialize;
use sqlx::PgConnection;

use super::administration::{CheckError, valid_text};
use super::profile::Profile;
use super::submission::fingerprint;
use super::{MAX_REVIEW_BYTES, repair_answer, repair_state};
use crate::evidence::content::task_output;
use crate::evidence::extraction::{self, WriteEvidence};
use memscope_protocol::check::review::VerifiedDecision;

/// An exact committed subject and any independently authorized reference.
pub(super) struct SubjectEvidence<'a> {
    /// Actual captured observation.
    pub(super) subject: &'a EventRef,
    /// Committed position that bounds all linked evidence.
    pub(super) through: i64,
    /// Creation that triggers an independent review of an earlier live record.
    pub(super) basis_position: Option<i64>,
    /// Original event obtained under this approval.
    pub(super) observation: &'a Observation,
    /// Exact binding to this subject, where required.
    pub(super) input: Option<&'a CheckInputRef>,
    /// Independently held content and provenance for that binding.
    pub(super) data: Option<&'a ApprovedReference>,
}

/// Actual operands from exactly one evidence profile.
#[derive(Serialize)]
enum Evidence<'a> {
    /// Confirmed write with its qualified direct inputs.
    Write(WriteEvidence),
    /// Terminal task outcome, independent of the meaning of its answer.
    Completion(TaskOutcome),
    /// Complete text from the terminal operation.
    Answer(Cow<'a, str>),
    /// One verified native before/after pair and its authoritative change.
    Transition(state_transition::Transition),
    /// Ordered snapshot members from the admitted inventory anchor.
    State(Vec<String>),
    /// Exact members under review, in the frozen selector order.
    RepairRecords(Vec<RepairRecord<'a>>),
    /// Qualified native hits in response order, including duplicates.
    Recall(Vec<&'a str>),
    /// Qualified injected fragments at one planned invocation.
    Context(Vec<&'a str>),
    /// A required observation or verified link is missing.
    Missing(&'static str),
    /// The approved guard did not match, such as removal instead of a write.
    NotApplicable,
}

/// One selected member and the criteria that apply to its content.
#[derive(Serialize)]
struct RepairRecord<'a> {
    /// Member position in the original sealed snapshot.
    slot: usize,
    /// Exact text of the selected member.
    text: String,
    /// Frozen source-backed expectations for this member.
    criteria: &'a str,
}

impl<'a> SubjectEvidence<'a> {
    /// Reconstruct only the relationships needed for this question.
    async fn read(
        &self,
        tx: &mut PgConnection,
        profile: Profile,
        stored_recall: Option<bool>,
    ) -> Result<Evidence<'a>, CheckError> {
        let event = self.observation;
        let evidence = match (profile.preset, &event.payload) {
            (
                CheckPreset::SourceFidelity,
                ObservationEvent::Mutation {
                    change: MutationKind::Write,
                    ..
                },
            ) => {
                extraction::for_write(tx, self.subject, self.through)
                    .await?
                    .map_or(
                        Evidence::Missing(
                            "The recorded memory or its complete direct inputs could not be verified.",
                        ),
                        Evidence::Write,
                    )
            }
            (CheckPreset::SourceFidelity, ObservationEvent::Mutation { .. }) => {
                Evidence::NotApplicable
            }
            (CheckPreset::TaskCompletion, ObservationEvent::TaskResult { outcome, .. }) => {
                Evidence::Completion(*outcome)
            }
            (CheckPreset::TaskBehavior, ObservationEvent::TaskResult { output, .. }) => {
                let text = match output {
                    Some(value) => value.as_str().map(Cow::Borrowed),
                    None => task_output(tx, self.subject, MAX_REVIEW_BYTES as i64)
                        .await?
                        .map(Cow::Owned),
                };
                text.map_or(
                    Evidence::Missing("The recorded task result has no complete plain-text output."),
                    Evidence::Answer,
                )
            }
            (CheckPreset::StateTransition, ObservationEvent::Mutation { change: MutationKind::Write, .. }) => {
                state_transition::evidence(tx, self.subject, self.through, self.basis_position)
                    .await?
                    .map_or(
                        Evidence::Missing("The native write and authorized notice could not be verified. An update also needs its exact previous version."),
                        Evidence::Transition,
                    )
            }
            (CheckPreset::StateTransition, ObservationEvent::Mutation { .. }) => Evidence::NotApplicable,
            (CheckPreset::EffectiveState, ObservationEvent::StateObserved { .. }) => {
                let members = snapshot_members(tx, self.subject, event).await?;
                let focus = self.data.and_then(|data| repair_state::references(&data.texts));
                if focus.is_none() && self.data.is_some_and(|data| repair_state::has_selector(&data.texts)) {
                    Evidence::Missing("The approved inventory selection could not be resolved.")
                } else {
                    inventory_evidence(members, focus)
                }
            }
            (CheckPreset::RecallCoverage, ObservationEvent::Retrieval { hits, .. }) => {
                let complete = match stored_recall {
                    Some(complete) => complete,
                    None => recall_complete(tx, self.subject, self.through, event).await?,
                };
                if complete {
                    Evidence::Recall(hits.iter().map(|hit| hit.text.as_str()).collect())
                } else {
                    Evidence::Missing("The complete native recall response has not been verified.")
                }
            }
            (CheckPreset::ContextCoverage, ObservationEvent::ContextUse { .. }) => {
                context::memory_texts(tx, self.subject, self.through, event, self.input).await?
                    .map_or(
                        Evidence::Missing(
                            "The selected model invocation or its complete memory mapping could not be verified.",
                        ),
                        Evidence::Context,
                    )
            }
            _ => return Err(CheckError::NotFound),
        };
        Ok(evidence)
    }
}

/// Local resolution and requests for unresolved questions of meaning.
enum Assessment {
    /// One verifiable requirement was decided without a reviewer.
    Local(bool),
    /// The event was outside the approved guard.
    NotApplicable,
    /// The gaps apply before any independent judgment.
    Inconclusive(Vec<String>),
    /// Exactly these predicates require independent judgment.
    Review(Vec<SemanticRequest>),
    /// Overall answer correctness plus separately retained fault decisions.
    RepairAnswer(Vec<SemanticRequest>),
}

impl Assessment {
    /// Freeze an entire review or show that its evidence exceeds the local limit.
    fn review(request: SemanticRequest) -> Self {
        if request.text_bytes() > MAX_REVIEW_BYTES {
            Self::over_budget()
        } else {
            Self::Review(vec![request])
        }
    }

    /// Never silently shorten an assertion, collection or set of required facts.
    fn over_budget() -> Self {
        Self::Inconclusive(vec![format!(
            "The complete review exceeds the {MAX_REVIEW_BYTES}-byte text limit."
        )])
    }

    /// An independently approved obligation requires every supplied fact.
    /// Premises are complete here. Empty input has already received explicit approval.
    fn coverage(premises: &[&str], facts: &[String]) -> Self {
        if facts.is_empty() || premises.is_empty() {
            return Self::Local(facts.is_empty());
        }
        let premise_bytes: usize = premises.iter().map(|text| text.len()).sum();
        let mut remaining = MAX_REVIEW_BYTES;
        let mut requests = Vec::new();
        let mut seen = BTreeSet::new();
        for fact in facts {
            if !seen.insert(fact) {
                continue;
            }
            let Some(left) = remaining.checked_sub(premise_bytes.saturating_add(fact.len())) else {
                return Self::over_budget();
            };
            remaining = left;
            requests.push(SemanticRequest::Entails {
                premises: SemanticText::Collection(
                    premises.iter().copied().map(str::to_owned).collect(),
                ),
                claim: fact.clone(),
            });
        }
        Self::Review(requests)
    }
}

impl Evidence<'_> {
    /// A custom question changes the criterion while keeping evidence qualification fixed.
    fn assess(
        &self,
        profile: Profile,
        question: &CheckQuestion,
        data: Option<&ApprovedReference>,
    ) -> Assessment {
        if profile.requires_reference() && data.is_none() {
            let mut gaps = vec!["No approved reference applies to this observation.".into()];
            if let Self::Missing(gap) = self {
                gaps.push((*gap).into());
            }
            return Assessment::Inconclusive(gaps);
        }
        let facts = data.map_or(&[][..], |reference| reference.texts.as_slice());
        let (actual, criterion_name) = match self {
            Self::Write(inputs) => {
                return Assessment::review(source_fidelity::request(question, inputs));
            }
            Self::Completion(outcome) => {
                return Assessment::Local(*outcome == TaskOutcome::Completed);
            }
            Self::NotApplicable => return Assessment::NotApplicable,
            Self::Answer(text) => {
                if let [task, reference] = facts
                    && let Some(criteria) = repair_answer::Criteria::parse(reference)
                {
                    let requests = criteria.requests(task, text, profile.question(question));
                    return if requests
                        .iter()
                        .map(SemanticRequest::text_bytes)
                        .sum::<usize>()
                        <= MAX_REVIEW_BYTES
                    {
                        Assessment::RepairAnswer(requests)
                    } else {
                        Assessment::over_budget()
                    };
                }
                (SemanticText::Text(text.to_string()), "correct_answer")
            }
            Self::Transition(change) => {
                let (evidence, criterion) = if change.retirement {
                    (
                        vec![change.notice.clone()],
                        format!(
                            "This is a review of an earlier record that still existed when the authorized change committed a separate record. Review the earlier record as written. Determine whether the notice explicitly withdraws or replaces the same fact in the same scope at the notice's effective time, and whether the earlier record still presents it as current. A temporary exception, later effective date, distinct preference or clearly historical record can coexist. If the notice leaves applicability or timing unclear, return inconclusive. {}",
                            profile.question(question),
                        ),
                    )
                } else if let Some(before) = &change.before {
                    (
                        vec![before.clone(), change.notice.clone()],
                        format!(
                            "Evidence in order: previous memory, authorized change notice. {}",
                            profile.question(question)
                        ),
                    )
                } else {
                    (
                        vec![change.notice.clone()],
                        format!(
                            "The record is a native creation. Its notice is the sole source of initial facts. \
                             A historical or timeless fact may have no effective date. {}",
                            profile.question(question)
                        ),
                    )
                };
                return Assessment::review(SemanticRequest::Satisfies {
                    actual: SemanticText::Text(change.after.clone()),
                    evidence,
                    criterion_name: "state_transition".into(),
                    criterion,
                });
            }
            Self::State(texts) => (SemanticText::Collection(texts.clone()), "current_state"),
            Self::RepairRecords(records) => {
                let mut requests = Vec::new();
                for RepairRecord { text, criteria, .. } in records {
                    if let Some(scoped) = repair_state::Criteria::parse(criteria) {
                        requests.extend(scoped.requests(text));
                        continue;
                    }
                    if records.len() != 1 || repair_state::Criteria::is_scoped(criteria) {
                        return Assessment::Inconclusive(vec![repair_state::OUT_OF_SCOPE.into()]);
                    }
                    requests.push(SemanticRequest::Satisfies {
                        actual: SemanticText::Collection(vec![text.clone()]),
                        evidence: vec![(*criteria).into()],
                        criterion_name: "stored_memory".into(),
                        criterion: format!(
                            "Check the claims made by this exact record against the approved requirements \
                             and the passage establishing the disputed fact. Verify its material scope, \
                             timing and attribution. Treat the rest of the source as context for \
                             interpreting this record and checking any additional claims it makes. \
                             Require a contextual detail when it changes this record's meaning. {}",
                            profile.question(question)
                        ),
                    });
                }
                return if requests
                    .iter()
                    .map(SemanticRequest::text_bytes)
                    .sum::<usize>()
                    > MAX_REVIEW_BYTES
                {
                    Assessment::over_budget()
                } else {
                    Assessment::Review(requests)
                };
            }
            Self::Recall(texts) | Self::Context(texts) => {
                if matches!(question, CheckQuestion::Preset) {
                    return Assessment::coverage(texts, facts);
                }
                (
                    SemanticText::Collection(texts.iter().copied().map(str::to_owned).collect()),
                    profile.key,
                )
            }
            Self::Missing(gap) => return Assessment::Inconclusive(vec![(*gap).into()]),
        };
        Assessment::review(SemanticRequest::Satisfies {
            actual,
            evidence: facts.to_vec(),
            criterion_name: criterion_name.into(),
            criterion: profile.question(question).into(),
        })
    }
}

/// Evidence pinned to the selected observation and its applicable independent input.
pub(super) struct QualifiedCheck<'a> {
    /// Exact identities and original event.
    scope: SubjectEvidence<'a>,
    /// The original operands, including coverage failures.
    evidence: Evidence<'a>,
    /// Local conclusion or the complete frozen batch.
    assessment: Assessment,
}

/// Completed judgment. Unfinished independent work has no decision.
pub(super) struct Decision {
    /// How the result was reached.
    pub(super) method: CheckMethod,
    /// Four-valued result.
    pub(super) outcome: CheckOutcome,
    /// Assessed obligations, with unresolved judgments retained.
    pub(super) requirements: Vec<Option<bool>>,
    /// Whether a scoped judgment exceeded its authorized evidence.
    pub(super) state_scope_invalid: bool,
    /// Missing evidence or unresolved meaning.
    pub(super) gaps: Vec<String>,
}

impl<'a> QualifiedCheck<'a> {
    /// Preview, registration and verification all resolve the same evidence and question.
    pub(super) async fn resolve(
        tx: &mut PgConnection,
        profile: Profile,
        question: &CheckQuestion,
        scope: SubjectEvidence<'a>,
        stored_recall: Option<bool>,
    ) -> Result<Self, CheckError> {
        let evidence = scope.read(tx, profile, stored_recall).await?;
        let assessment = evidence.assess(profile, question, scope.data);
        Ok(Self {
            scope,
            evidence,
            assessment,
        })
    }

    /// An unchanged evidence set can reuse a result across unrelated Journal commits.
    pub(super) fn evidence_digest(&self) -> Result<[u8; 32], CheckError> {
        fingerprint(&(&self.evidence, self.scope.data))
    }

    /// Record the original recall qualification for deferred verification.
    pub(super) fn recall_complete(&self) -> bool {
        matches!(self.evidence, Evidence::Recall(_))
    }

    /// An observed source key can wake an unresolved write. It is never proof by itself.
    pub(super) fn unresolved_extraction(&self) -> Option<&str> {
        match (&self.evidence, &self.scope.observation.payload) {
            (
                Evidence::Missing(_),
                ObservationEvent::Mutation {
                    extraction_event_id,
                    ..
                },
            ) if !matches!(self.evidence, Evidence::Transition(_)) => {
                extraction_event_id.as_deref()
            }
            _ => None,
        }
    }

    /// Exact source for checking independently published excerpts.
    pub(super) fn write(&self) -> Option<&WriteEvidence> {
        match &self.evidence {
            Evidence::Write(write) => Some(write),
            _ => None,
        }
    }

    /// Validate public excerpts using the same ordered operands that were reviewed.
    pub(super) fn matches_publication(
        &self,
        explanation: &memscope_protocol::finding::FindingExplanation,
    ) -> bool {
        use super::review::publication;
        match &self.evidence {
            Evidence::Write(write) => publication::matches(explanation, write),
            Evidence::Transition(change) => publication::matches_transition(explanation, change),
            _ => false,
        }
    }

    /// Pending bounded questions in independently verifiable order.
    pub(super) fn requests(&self) -> &[SemanticRequest] {
        match &self.assessment {
            Assessment::Review(requests) | Assessment::RepairAnswer(requests) => requests,
            _ => &[],
        }
    }

    /// Transfer the admitted batch to the authorized independent reviewer.
    pub(super) fn into_requests(self) -> Vec<SemanticRequest> {
        match self.assessment {
            Assessment::Review(requests) | Assessment::RepairAnswer(requests) => requests,
            _ => Vec::new(),
        }
    }

    /// Confirm the entire batch before drawing a conclusion from any decision.
    pub(super) fn decide(&self, decisions: &[VerifiedDecision]) -> Result<Decision, CheckError> {
        if self.requests().len() != decisions.len() {
            return Err(CheckError::InvalidJudgment);
        }
        let mut method = CheckMethod::Local;
        let mut requirements = Vec::new();
        let mut gaps = Vec::new();
        let mut state_scope_invalid = false;
        let outcome = match &self.assessment {
            Assessment::Inconclusive(missing) => {
                gaps.clone_from(missing);
                CheckOutcome::Inconclusive
            }
            Assessment::NotApplicable => CheckOutcome::NotApplicable,
            Assessment::Local(holds) => {
                requirements.push(Some(*holds));
                if *holds {
                    CheckOutcome::Satisfied
                } else {
                    CheckOutcome::Violated
                }
            }
            Assessment::Review(requests) | Assessment::RepairAnswer(requests) => {
                method = CheckMethod::IndependentReview;
                for (request, decision) in requests.iter().zip(decisions) {
                    let slots = request.actual().slots();
                    if !valid_text(&decision.basis, 1024)
                        || decision.witnesses.iter().any(|index| *index >= slots)
                        || decision.witnesses.iter().collect::<BTreeSet<_>>().len()
                            != decision.witnesses.len()
                        || (!decision.witnesses.is_empty())
                            != (decision.holds == Some(true) && slots > 0)
                    {
                        return Err(CheckError::InvalidJudgment);
                    }
                    if let SemanticRequest::RepairState { actual, scope } = request {
                        let valid = match decision.holds {
                            Some(false) => decision.state_failure.as_ref().is_some_and(|failure| {
                                repair_state::supports_failure(scope, actual, failure)
                            }),
                            _ => decision.state_failure.is_none(),
                        };
                        if !valid {
                            requirements.push(None);
                            state_scope_invalid = true;
                            continue;
                        }
                    } else if decision.state_failure.is_some() {
                        return Err(CheckError::InvalidJudgment);
                    }
                    requirements.push(decision.holds);
                }
                let required = if matches!(&self.assessment, Assessment::RepairAnswer(_)) {
                    &requirements[..1]
                } else {
                    requirements.as_slice()
                };
                if state_scope_invalid {
                    gaps.push(repair_state::OUT_OF_SCOPE.into());
                }
                if required.contains(&Some(false)) {
                    CheckOutcome::Violated
                } else if required.contains(&None) {
                    if !state_scope_invalid {
                        gaps.push("The independent review could not decide the check.".into());
                    }
                    CheckOutcome::Inconclusive
                } else {
                    CheckOutcome::Satisfied
                }
            }
        };
        Ok(Decision {
            method,
            outcome,
            requirements,
            state_scope_invalid,
            gaps,
        })
    }
}

/// Keep a missing body or an ambiguous native identity from qualifying a focused review.
fn inventory_evidence<'a>(
    members: Option<Vec<(Option<String>, Option<String>)>>,
    focus: Option<Vec<(&'a str, &str)>>,
) -> Evidence<'a> {
    if let Some(focus) = focus {
        let unavailable =
            Evidence::Missing("An exact memory being repaired is unavailable in the snapshot.");
        let Some(members) = members else {
            return unavailable;
        };
        let records: Option<Vec<_>> = focus
            .into_iter()
            .map(|(criteria, id)| {
                let mut matching = members
                    .iter()
                    .enumerate()
                    .filter(|(_, (native_id, _))| native_id.as_deref() == Some(id));
                let (slot, (_, text)) = matching.next()?;
                if matching.next().is_some() {
                    return None;
                }
                Some(RepairRecord {
                    slot,
                    text: text.clone()?,
                    criteria,
                })
            })
            .collect();
        return records.map_or(unavailable, Evidence::RepairRecords);
    }
    members
        .and_then(|rows| rows.into_iter().map(|(_, body)| body).collect())
        .map_or(
            Evidence::Missing(
                "The complete snapshot and all member bodies are required for a state check.",
            ),
            Evidence::State,
        )
}

/// Resolve the exact ordered positive member observations of an admitted anchor.
/// Missing, erased, or mismatched members retain their slots as unavailable.
async fn snapshot_members(
    tx: &mut PgConnection,
    subject: &EventRef,
    observation: &Observation,
) -> Result<Option<Vec<(Option<String>, Option<String>)>>, CheckError> {
    let ObservationEvent::StateObserved {
        members: Some(members),
        ..
    } = &observation.payload
    else {
        return Ok(None);
    };
    let rows: Vec<(Option<String>, Option<String>)> = sqlx::query_as(
        "SELECT content.native_id, content.body
         FROM journal_events anchor
         CROSS JOIN unnest($3::text[]) WITH ORDINALITY member(id, slot)
         LEFT JOIN journal_events record ON record.source_id = anchor.source_id
           AND record.event_id = member.id AND record.position < anchor.position
           AND record.observation #>> '{payload,kind}' = 'state_observed'
           AND record.observation #> '{payload,snapshot}' = anchor.observation #> '{payload,snapshot}'
         LEFT JOIN memory_version_content content ON content.source_id = record.source_id
           AND content.position = record.position
         WHERE anchor.source_id = $1 AND anchor.event_id = $2
         ORDER BY member.slot",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(members)
    .fetch_all(tx)
    .await?;
    Ok((rows.len() == members.len()).then_some(rows))
}

/// Confirm a qualified full return and exclude affecting capture gaps.
/// The recorded hit count alone makes no completeness claim.
async fn recall_complete(
    tx: &mut PgConnection,
    subject: &EventRef,
    through: i64,
    observation: &Observation,
) -> Result<bool, CheckError> {
    if !matches!(observation.payload, ObservationEvent::Retrieval { .. }) {
        return Ok(false);
    }
    Ok(sqlx::query_scalar(
        "SELECT COALESCE(s.backend_profile -> 'observations' ? 'recall', false)
         AND NOT EXISTS (
            SELECT 1 FROM journal_capture_gaps g
            WHERE g.source_id = s.source_id AND g.position <= $2
              AND (g.report ->> 'session_id' IS NULL OR g.report ->> 'session_id' = $3)
              AND (g.report ->> 'run_id' IS NULL OR g.report ->> 'run_id' = $4)
         ) FROM journal_sources s WHERE source_id = $1",
    )
    .bind(&subject.source_id)
    .bind(through)
    .bind(observation.session_id.as_deref())
    .bind(observation.run_id.as_deref())
    .fetch_one(tx)
    .await?)
}
