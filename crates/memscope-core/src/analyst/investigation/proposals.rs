//! Store a tentative explanation for human review without changing any decision.
//!
//! The peer only supplies local citation numbers. Recheck every disclosed
//! document, including uncited ones, before displaying free text to an operator.

use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::evidence::LinkedEvidenceKind as Kind;
use memscope_protocol::investigation::evidence::{
    Origin, Publication, RepairFeedback, RevisionFeedback,
};
use memscope_protocol::investigation::proposal::{
    AnalystProposal, ProposalReceipt, SubmitHypothesis,
};
use sha2::{Digest, Sha256};
use sqlx::types::Json;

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
    pub(super) async fn repair_feedback(&self) -> Result<Option<RepairFeedback>, Error> {
        if self.round != REPAIR_REVISION {
            return Ok(None);
        }
        let version = parse_revision(&self.finding.revision)?;
        let (round, Json(mut feedback)) = sqlx::query_as::<_, (i16, Json<RepairFeedback>)>(
            "SELECT round, repair_feedback FROM finding_experiment_attempts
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
        feedback.covered_concerns = prior.covered_concerns();
        Ok(Some(feedback))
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
        let repair_feedback = self.repair_feedback().await?;
        if let Some(previous) = &repair_feedback
            && (request.affected_task != previous.affected_task
                || request.normal_task != previous.normal_task
                || replacement.as_ref().is_some_and(|replacement| {
                    replacement
                        .split_whitespace()
                        .eq(previous.replacement.split_whitespace())
                }))
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let proposal = AnalystProposal {
            through: self.cut.through,
            hypothesis: request.hypothesis,
            affected_task: request.affected_task,
            normal_task: request.normal_task,
            prediction: request.prediction,
            replacement,
            edits: request.edits,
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
        let mut ranges = citations.iter().filter(|item| {
            matches!(
                item.location.origin,
                Origin::Recording { field, .. } if field == kind
            )
        });
        let Some(first) = ranges.next() else {
            return Err(Error::InvalidEvidenceRequest);
        };
        // The ledger issues disjoint ranges in a single immutable field.
        let covered = std::iter::once(first)
            .chain(ranges)
            .map(|item| item.location.end - item.location.start)
            .sum::<usize>();
        if covered != first.length
            || (kind == Kind::StoredMemory
                && first.fingerprint == <[u8; 32]>::from(Sha256::digest(text.as_bytes())))
        {
            return Err(Error::InvalidEvidenceRequest);
        }
    }
    Ok(())
}

impl Journal {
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
