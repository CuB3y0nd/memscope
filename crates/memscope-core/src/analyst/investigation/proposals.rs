//! Store a tentative explanation for human review without changing any decision.
//!
//! The peer only supplies local citation numbers. Recheck every disclosed
//! document, including uncited ones, before displaying free text to an operator.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::evidence::LinkedEvidenceKind as Kind;
use memscope_protocol::investigation::evidence::{
    Origin, Publication, RepairFeedback, RevisionFeedback,
};
use memscope_protocol::investigation::proposal::{
    AnalystProposal, MAX_REPAIR_RECORDS, ProposalReceipt, RelatedEdit, RelatedReplacement,
    SubmitHypothesis,
};
use sha2::{Digest, Sha256};
use sqlx::types::Json;
use uuid::Uuid;

use super::edits::compose;
use super::passages::Seen;
use super::session::valid_input;
use super::{EvidenceCut, Investigation, Scope};
use crate::experiments::attempts::REPAIR_REVISION;
use crate::findings::parse_revision;
use crate::{Error, Journal};

impl Investigation {
    /// Reauthorize the first proposal before using its questions or feedback.
    pub(super) async fn revision_feedback(&self) -> Result<Option<RevisionFeedback>, Error> {
        if self.round != 2 {
            return Ok(None);
        }
        let prior = self
            .journal
            .proposal_at(&self.finding, Some(1))
            .await?
            .ok_or(Error::NotFound)?;
        let reason: String = sqlx::query_scalar(
            "SELECT feedback FROM finding_task_reviews
             WHERE finding_revision = $1 AND round = 1 AND feedback IS NOT NULL",
        )
        .bind(parse_revision(&self.finding.revision)?)
        .fetch_optional(&self.journal.pool)
        .await?
        .ok_or(Error::NotFound)?;
        Ok(Some(RevisionFeedback {
            affected_task: prior.affected_task,
            normal_task: prior.normal_task,
            reason,
        }))
    }

    /// Release only the failed slots and frozen questions to the repair revision.
    pub(super) async fn repair_feedback(&self) -> Result<Option<(Uuid, RepairFeedback)>, Error> {
        if self.round != REPAIR_REVISION {
            return Ok(None);
        }
        let version = parse_revision(&self.finding.revision)?;
        let (experiment, round, Json(mut feedback)) =
            sqlx::query_as::<_, (Uuid, i16, Json<RepairFeedback>)>(
                "SELECT experiment_id, round, repair_feedback FROM finding_experiment_attempts
                 WHERE finding_revision=$1 AND revisable AND round < 3
                 ORDER BY execution DESC LIMIT 1",
            )
            .bind(version)
            .fetch_optional(&self.journal.pool)
            .await?
            .ok_or(Error::NotFound)?;
        let prior = self
            .journal
            .proposal_at(&self.finding, Some(round))
            .await?
            .ok_or(Error::NotFound)?;
        if prior.replacement.as_deref() != Some(&feedback.replacement)
            || prior.affected_task != feedback.affected_task
            || prior.normal_task != feedback.normal_task
        {
            return Err(Error::NotFound);
        }
        if self
            .repair_experiment
            .is_some_and(|pinned| pinned != experiment)
        {
            return Err(Error::NotFound);
        }
        feedback.covered_concerns = prior.covered_concerns();
        Ok(Some((experiment, feedback)))
    }

    /// Persist one falsifiable explanation and server-issued citations. The
    /// primary key prevents another launch from overwriting the first review.
    ///
    /// # Errors
    /// Rejects unknown references, incomplete edit evidence, superseded scopes,
    /// conflicting submissions or unavailable storage.
    pub async fn submit(&mut self, request: SubmitHypothesis) -> Result<ProposalReceipt, Error> {
        if !self.started
            || !valid_input(&request.hypothesis, 1024)
            || !valid_input(&request.affected_task, 1024)
            || !valid_input(&request.normal_task, 1024)
            || request
                .affected_task
                .trim()
                .eq_ignore_ascii_case(request.normal_task.trim())
            || !valid_input(&request.prediction, 1024)
            || request.citations.is_empty()
            || request.citations.len() > self.history.seen.len()
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let mut citations = Vec::with_capacity(request.citations.len());
        for handle in request.citations {
            let seen = self.history.cited(handle)?;
            if citations.contains(&seen) {
                return Err(Error::InvalidEvidenceRequest);
            }
            citations.push(seen);
        }
        if self.cut.task_result_position.is_some()
            && [Kind::TaskInput, Kind::ModelUse, Kind::TaskAnswer]
                .iter()
                .any(|required| {
                    !citations.iter().any(|item| {
                        matches!(item.location.origin, Origin::Recording { field, .. } if field == *required)
                    })
                })
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let mut replacement = request.replacement;
        if replacement.is_some() || !request.edits.is_empty() {
            let scope = self
                .journal
                .investigation_scope(&self.finding)
                .await?
                .ok_or(Error::NotFound)?;
            let mut review = self
                .journal
                .finding_review(
                    &self.journal.read_token,
                    &self.finding.id,
                    &self.finding.revision,
                )
                .await?;
            let needs_previous = review
                .transition
                .as_ref()
                .is_some_and(|change| change.prior_version_id.is_some());
            let explanation = review.take_explanation();
            if request.edits.is_empty() {
                if explanation.is_some_and(|explanation| !explanation.concerns.is_empty()) {
                    return Err(Error::InvalidEvidenceRequest);
                }
            } else {
                if replacement.is_some() {
                    return Err(Error::InvalidEvidenceRequest);
                }
                let explanation = explanation.ok_or(Error::InvalidEvidenceRequest)?;
                for key in
                    std::iter::once(0).chain(explanation.concerns.iter().enumerate().filter_map(
                        |(index, concern)| concern.evidence_needed.is_none().then_some(index + 1),
                    ))
                {
                    if !request
                        .edits
                        .iter()
                        .any(|edit| edit.concerns.contains(&key))
                    {
                        return Err(Error::InvalidEvidenceRequest);
                    }
                }
                let primary = explanation
                    .write_excerpt
                    .as_deref()
                    .ok_or(Error::InvalidEvidenceRequest)?;
                let targets: Vec<_> = std::iter::once(primary)
                    .chain(
                        explanation
                            .concerns
                            .iter()
                            .map(|concern| concern.write_excerpt.as_str()),
                    )
                    .collect();
                let original = self
                    .journal
                    .recorded_field(&self.finding, &scope, self.cut, Kind::StoredMemory)
                    .await?
                    .ok_or(Error::InvalidEvidenceRequest)?;
                let edits: Vec<_> = request.edits.iter().collect();
                replacement = Some(compose(&original.text, &edits, &targets)?);
            }
            let text = replacement
                .as_deref()
                .ok_or(Error::InvalidEvidenceRequest)?;
            validate_edit(text, &citations, needs_previous)?;
        }
        if let Some(previous) = self.revision_feedback().await?
            && request
                .affected_task
                .trim()
                .eq_ignore_ascii_case(previous.affected_task.trim())
            && request
                .normal_task
                .trim()
                .eq_ignore_ascii_case(previous.normal_task.trim())
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let repair_feedback = self.repair_feedback().await?.map(|(_, feedback)| feedback);
        if let Some(previous) = &repair_feedback
            && (request.affected_task != previous.affected_task
                || request.normal_task != previous.normal_task
                || (request.related_edits.is_empty()
                    && replacement.as_ref().is_some_and(|replacement| {
                        replacement
                            .split_whitespace()
                            .eq(previous.replacement.split_whitespace())
                    })))
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        if request.related_edits.len() > MAX_REPAIR_RECORDS - usize::from(replacement.is_some()) {
            return Err(Error::InvalidEvidenceRequest);
        }
        let related_edits = self
            .resolve_related_edits(request.related_edits, &citations, repair_feedback.as_ref())
            .await?;
        let proposal = AnalystProposal {
            through: self.cut.through,
            hypothesis: request.hypothesis,
            affected_task: request.affected_task,
            normal_task: request.normal_task,
            prediction: request.prediction,
            replacement,
            edits: request.edits,
            related_edits,
            citations: citations
                .into_iter()
                .map(|item| item.location.clone())
                .collect(),
        };
        if let Some(previous) = repair_feedback
            && proposal.replacement.is_some()
            && proposal.covered_concerns() != previous.covered_concerns
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let scope = self.current_scope().await?;
        if !self
            .journal
            .evidence_available(&self.finding, &scope, self.cut, &self.history.seen)
            .await?
        {
            return Err(Error::NotFound);
        }
        let version = parse_revision(&self.finding.revision)?;
        let saved = sqlx::query(
            "INSERT INTO finding_proposals (finding_revision,proposal,evidence,round)
             SELECT f.revision, $3, $4, $5 FROM public_finding_revisions f
             JOIN finding_investigations work ON work.finding_revision = f.revision
             WHERE f.finding_id = $1 AND f.revision = $2 AND f.current AND work.interrupted_at IS NULL
             ON CONFLICT DO NOTHING",
        )
        .bind(&self.finding.id)
        .bind(version)
        .bind(Json(&proposal))
        .bind(Json(&self.history.seen))
        .bind(self.round)
        .execute(&self.journal.pool)
        .await?;
        if saved.rows_affected() == 1 {
            return Ok(ProposalReceipt::Recorded);
        }
        match self
            .journal
            .proposal_at(&self.finding, Some(self.round))
            .await?
        {
            Some(previous) if previous == proposal => Ok(ProposalReceipt::AlreadyRecorded),
            Some(_) => Err(Error::Conflict),
            None => Err(Error::NotFound),
        }
    }

    /// Admit only exact companion slots from the current failed repair and
    /// only when another independently reviewed Finding confirms that write.
    async fn resolve_related_edits(
        &self,
        mut requested: Vec<RelatedReplacement>,
        citations: &[&Seen],
        feedback: Option<&RepairFeedback>,
    ) -> Result<Vec<RelatedEdit>, Error> {
        if requested.is_empty() {
            return Ok(Vec::new());
        }
        let experiment = self
            .repair_experiment
            .ok_or(Error::InvalidEvidenceRequest)?;
        let feedback = feedback.ok_or(Error::InvalidEvidenceRequest)?;
        requested.sort_unstable_by_key(|edit| edit.repair_slot);
        if requested
            .windows(2)
            .any(|pair| pair[0].repair_slot == pair[1].repair_slot)
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let mut edits = Vec::with_capacity(requested.len());
        for edit in requested {
            let slot = feedback
                .related_memories
                .iter()
                .find(|known| known.recall_position == edit.repair_slot)
                .ok_or(Error::InvalidEvidenceRequest)?;
            if !valid_input(&edit.replacement, 4096)
                || edits
                    .iter()
                    .any(|known: &RelatedEdit| known.subject == slot.write)
            {
                return Err(Error::InvalidEvidenceRequest);
            }
            for field in [Kind::RepairCompanionMemory, Kind::RepairCompanionSource] {
                let ranges = citations.iter().filter(|item| {
                    matches!(&item.location.origin,
                        Origin::RepairCompanion { field: kind, experiment: attempt, recall_position, event, .. }
                            if *kind == field && *attempt == experiment && *recall_position == edit.repair_slot
                            && (field != Kind::RepairCompanionMemory || event == &slot.write))
                });
                complete_citation(
                    ranges.copied(),
                    (field == Kind::RepairCompanionMemory).then_some(edit.replacement.as_str()),
                )?;
            }
            let finding = self
                .journal
                .companion_finding(&slot.write, None)
                .await?
                .ok_or(Error::InvalidEvidenceRequest)?;
            edits.push(RelatedEdit {
                subject: slot.write.clone(),
                finding,
                replacement: edit.replacement,
            });
        }
        edits.sort_unstable_by(|a, b| {
            (&a.subject.source_id, &a.subject.event_id)
                .cmp(&(&b.subject.source_id, &b.subject.event_id))
        });
        Ok(edits)
    }
}

/// A suggestion scoped to a single write requires the complete recorded claim
/// and source message. A nearby passage can support a hypothesis alone.
fn validate_edit(text: &str, citations: &[&Seen], needs_previous: bool) -> Result<(), Error> {
    if !valid_input(text, 4096) {
        return Err(Error::InvalidEvidenceRequest);
    }
    let mut fields = vec![Kind::StoredMemory, Kind::SourceMessage];
    if needs_previous {
        fields.push(Kind::PreviousMemory);
    }
    for kind in fields {
        let ranges = citations.iter().filter(|item| {
            matches!(
                item.location.origin,
                Origin::Recording { field, .. } if field == kind
            )
        });
        complete_citation(
            ranges.copied(),
            (kind == Kind::StoredMemory).then_some(text),
        )?;
    }
    Ok(())
}

/// Require non-overlapping coverage of the complete immutable field.
fn complete_citation<'a>(
    mut ranges: impl Iterator<Item = &'a Seen>,
    replacement: Option<&str>,
) -> Result<(), Error> {
    let first = ranges.next().ok_or(Error::InvalidEvidenceRequest)?;
    let mut covered = first.location.end - first.location.start;
    for item in ranges {
        if item.location.origin != first.location.origin || item.fingerprint != first.fingerprint {
            return Err(Error::InvalidEvidenceRequest);
        }
        covered += item.location.end - item.location.start;
    }
    if covered != first.length
        || replacement.is_some_and(|text| {
            first.fingerprint == <[u8; 32]>::from(Sha256::digest(text.as_bytes()))
        })
    {
        return Err(Error::InvalidEvidenceRequest);
    }
    Ok(())
}

impl Journal {
    /// Find or reauthorize the independent Finding of an exact companion write.
    async fn companion_finding(
        &self,
        write: &EventRef,
        expected: Option<&FindingRef>,
    ) -> Result<Option<FindingRef>, Error> {
        let row: Option<(String, String)> = sqlx::query_as(
            "SELECT f.finding_id, f.revision::text
             FROM journal_events e JOIN current_reviewed_memory_writes r
               ON r.source_id=e.source_id AND r.version_id=e.observed_version_id
             JOIN public_finding_revisions f ON f.revision=r.finding_revision
             JOIN check_attempts a ON a.attempt_id=f.result->>'check_id'
             WHERE e.source_id=$1 AND e.event_id=$2 AND f.current
               AND a.proof->>'method'='independent_review'
               AND f.result #>> '{subject,event_id}'=$2 AND f.result #>> '{subject,source_id}'=$1
               AND ($3::text IS NULL OR (f.finding_id=$3 AND f.revision::text=$4))
             ORDER BY f.revision DESC LIMIT 1",
        )
        .bind(&write.source_id)
        .bind(&write.event_id)
        .bind(expected.map(|finding| finding.id.as_str()))
        .bind(expected.map(|finding| finding.revision.as_str()))
        .fetch_optional(&self.pool)
        .await?;
        Ok(row.map(|(id, revision)| FindingRef { id, revision }))
    }

    /// Return the unverified suggestion only while the original public Finding
    /// and every disclosed input remain available under the current grant.
    ///
    /// # Errors
    /// Rejects invalid credentials, missing Findings and storage failures.
    pub async fn investigation_proposal(
        &self,
        token: &str,
        finding: &FindingRef,
    ) -> Result<Option<AnalystProposal>, Error> {
        self.authorize_read(token)?;
        self.proposal_at(finding, None).await
    }

    async fn proposal_at(
        &self,
        finding: &FindingRef,
        round: Option<i16>,
    ) -> Result<Option<AnalystProposal>, Error> {
        let Some((round, proposal)) = self.read_proposal(finding, round).await? else {
            return Ok(None);
        };
        if round == REPAIR_REVISION {
            let prior: Option<i16> = sqlx::query_scalar(
                "SELECT round FROM finding_experiment_attempts
                 WHERE finding_revision=$1 AND revisable AND round < 3
                 ORDER BY execution DESC LIMIT 1",
            )
            .bind(parse_revision(&finding.revision)?)
            .fetch_optional(&self.pool)
            .await?;
            let Some(prior) = prior else { return Ok(None) };
            if self.read_proposal(finding, Some(prior)).await?.is_none() {
                return Ok(None);
            }
        }
        Ok(Some(proposal))
    }

    /// Revalidate the scope of every field disclosed in this exact proposal.
    async fn read_proposal(
        &self,
        finding: &FindingRef,
        round: Option<i16>,
    ) -> Result<Option<(i16, AnalystProposal)>, Error> {
        let revision = parse_revision(&finding.revision)?;
        let row: Option<(i16, Json<AnalystProposal>, Json<Vec<Seen>>)> = sqlx::query_as(
            "SELECT p.round, p.proposal, p.evidence FROM finding_proposals p
             JOIN public_finding_revisions f ON f.revision = p.finding_revision
             WHERE f.finding_id=$1 AND f.revision=$2 AND f.current
               AND ($3::smallint IS NULL OR p.round = $3)
             ORDER BY p.round DESC LIMIT 1",
        )
        .bind(&finding.id)
        .bind(revision)
        .bind(round)
        .fetch_optional(&self.pool)
        .await?;
        let Some((round, Json(proposal), Json(evidence))) = row else {
            return Ok(None);
        };
        let Some(scope) = self.investigation_scope(finding).await? else {
            return Ok(None);
        };
        let cut = EvidenceCut {
            through: proposal.through,
            model_use_position: scope.model_use_position,
            task_result_position: scope.task_result_position,
        };
        if !scope.prepared
            || scope.through < cut.through.get()
            || !self
                .evidence_available(finding, &scope, cut, &evidence)
                .await?
        {
            return Ok(None);
        }
        for edit in &proposal.related_edits {
            if self
                .companion_finding(&edit.subject, Some(&edit.finding))
                .await?
                .is_none()
            {
                return Ok(None);
            }
        }
        Ok(Some((round, proposal)))
    }

    /// Resolve each distinct field once. A withdrawn publication or erased body
    /// can no longer support displaying the suggestion, even via a cached excerpt.
    async fn evidence_available(
        &self,
        finding: &FindingRef,
        scope: &Scope,
        cut: EvidenceCut,
        evidence: &[Seen],
    ) -> Result<bool, Error> {
        for (index, item) in evidence.iter().enumerate() {
            let origin = &item.location.origin;
            if evidence[..index]
                .iter()
                .any(|seen| &seen.location.origin == origin)
            {
                continue;
            }
            let document = match origin {
                Origin::Recording { field, .. } => {
                    self.recorded_field(finding, scope, cut, *field).await?
                }
                Origin::RepairCompanion {
                    field,
                    experiment,
                    recall_position,
                    ..
                } => {
                    self.repair_companion(
                        finding,
                        scope,
                        cut,
                        *field,
                        (*experiment, *recall_position),
                    )
                    .await?
                }
                Origin::Review => self.published_field(finding, &Publication::Review).await?,
                Origin::Comparison { reference, part } => {
                    self.published_field(
                        finding,
                        &Publication::Comparison {
                            revision: reference.revision.clone(),
                            part: *part,
                        },
                    )
                    .await?
                }
            };
            if !document
                .is_some_and(|doc| &doc.origin == origin && doc.fingerprint() == item.fingerprint)
            {
                return Ok(false);
            }
        }
        Ok(true)
    }
}
