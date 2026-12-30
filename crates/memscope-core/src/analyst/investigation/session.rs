//! Call allowance and reauthorization for a single local MCP peer.

use memscope_protocol::investigation::evidence::{
    InvestigationContext, LinkedEvidenceKind as Kind, Publication, ReadLinkedEvidence,
    ReadPublishedResult, ReadReceipt, StartingField,
};

use super::{FOLLOWUP_BYTES, INITIAL_BYTES, Investigation, Scope};
use crate::Error;
use crate::checks::CheckError;

impl Investigation {
    /// Read the approved question and selected initial evidence once. The
    /// launcher pins comparisons and the Journal cut before the first call.
    ///
    /// # Errors
    /// Rejects a repeated start, revoked scope or unreadable requirement.
    pub async fn initial(&mut self) -> Result<InvestigationContext, Error> {
        let scope = self.charge_read().await?;
        if self.started {
            return Err(Error::Conflict);
        }
        let explanation = self
            .journal
            .check_explanation(&self.journal.read_token, &scope.result.check)
            .await
            .map_err(|reason| match reason {
                CheckError::Storage(error) => Error::Storage(error),
                CheckError::Json(error) => Error::Json(error),
                _ => Error::NotFound,
            })?;
        let mut initial_evidence = Vec::new();
        let mut history = super::ReadHistory::default();
        for kind in scope.starting_fields() {
            let document = self
                .journal
                .recorded_field(&self.finding, &scope, self.cut, kind)
                .await?;
            if self.cut.task_result_position.is_some()
                && matches!(kind, Kind::ModelUse | Kind::TaskInput | Kind::TaskAnswer)
                && document.is_none()
            {
                return Err(Error::NotFound);
            }
            let passage = history.read(document, None, INITIAL_BYTES)?;
            initial_evidence.push(StartingField { kind, passage });
        }
        let review = match self
            .journal
            .published_field(&self.finding, &Publication::Review)
            .await?
        {
            // Publication bounds the reason to 1024 bytes and each quote to 512.
            Some(document) => Some(history.read(Some(document), None, 2304)?),
            None => None,
        };
        let revision_feedback = self.revision_feedback().await?;
        let repair_feedback = self
            .repair_feedback()
            .await?
            .map(|(_, feedback)| feedback.for_peer());
        let (available, _) = self.journal.published_results(&self.finding).await?;
        self.comparisons
            .retain(|entry| available.iter().any(|item| item.revision == entry.revision));
        self.history = history;
        self.started = true;
        Ok(InvestigationContext {
            finding: self.finding.clone(),
            question: scope.question()?,
            requirement: explanation.statement,
            checked_at: scope.result.checked_at.clone(),
            through: self.cut.through,
            initial_evidence,
            review,
            revision_feedback,
            repair_feedback,
            comparisons: self.comparisons.clone(),
            comparisons_truncated: self.comparisons_truncated,
            reads_left: self.remaining_reads,
        })
    }

    /// Answer one missing question along an exact observation relationship.
    ///
    /// # Errors
    /// Rejects unstarted, expired or exhausted scopes and invalid questions.
    pub async fn read(&mut self, request: ReadLinkedEvidence) -> Result<ReadReceipt, Error> {
        let scope = self.followup(&request.question).await?;
        let document = match (request.kind.is_repair_companion(), request.repair_slot) {
            (true, Some(slot)) => match self.repair_experiment {
                Some(experiment) => {
                    self.journal
                        .repair_companion(
                            &self.finding,
                            &scope,
                            self.cut,
                            request.kind,
                            (experiment, slot),
                        )
                        .await?
                }
                None => None,
            },
            (false, None) => {
                self.journal
                    .recorded_field(&self.finding, &scope, self.cut, request.kind)
                    .await?
            }
            _ => return Err(Error::InvalidEvidenceRequest),
        };
        Ok(ReadReceipt {
            reads_left: self.remaining_reads,
            passage: self
                .history
                .read(document, request.continuation, FOLLOWUP_BYTES)?,
        })
    }

    /// Read an approved explanation or a single published comparison field.
    ///
    /// # Errors
    /// Rejects unlisted revisions, unavailable Findings or exhausted allowances.
    pub async fn published(&mut self, request: ReadPublishedResult) -> Result<ReadReceipt, Error> {
        self.followup(&request.question).await?;
        if let Publication::Comparison { revision, .. } = &request.result
            && !self
                .comparisons
                .iter()
                .any(|entry| &entry.revision == revision)
        {
            return Err(Error::NotFound);
        }
        let document = self
            .journal
            .published_field(&self.finding, &request.result)
            .await?;
        Ok(ReadReceipt {
            reads_left: self.remaining_reads,
            passage: self
                .history
                .read(document, request.continuation, FOLLOWUP_BYTES)?,
        })
    }

    /// The peer must name a gap. It cannot expand scope by including arbitrary identifiers.
    async fn followup(&mut self, question: &str) -> Result<Scope, Error> {
        let scope = self.charge_read().await?;
        if !self.started || !valid_input(question, 512) {
            return Err(Error::InvalidEvidenceRequest);
        }
        Ok(scope)
    }

    /// Count repeats as well as successful expansions against the same allowance.
    async fn charge_read(&mut self) -> Result<Scope, Error> {
        self.remaining_reads = self
            .remaining_reads
            .checked_sub(1)
            .ok_or(Error::ContentBudgetExceeded)?;
        self.current_scope().await
    }

    /// Recheck the current approval without advancing the pinned evidence cut.
    pub(super) async fn current_scope(&self) -> Result<Scope, Error> {
        self.journal
            .investigation_scope(&self.finding)
            .await?
            .filter(|scope| scope.prepared)
            .ok_or(Error::NotFound)
    }
}

/// A bounded literal string that can also be safely persisted in PostgreSQL text.
pub(super) fn valid_input(text: &str, limit: usize) -> bool {
    !text.trim().is_empty() && text.len() <= limit && !text.contains('\0')
}
