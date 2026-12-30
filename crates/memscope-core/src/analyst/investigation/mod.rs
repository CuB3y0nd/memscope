//! Prepare local Analyst evidence and follow verified relations at one fixed cut.

mod documents;
mod edits;
mod focus;
mod passages;
mod proposals;
mod session;

use memscope_protocol::check::CheckResult;
use memscope_protocol::evidence::JournalPosition;
use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::evidence::{LinkedEvidenceKind as Kind, PublishedResult};
use memscope_protocol::investigation::{
    InvestigationEvidence, InvestigationPreparation, InvestigationPreview, InvestigationSettings,
};
use sqlx::{FromRow, types::Json};

use self::passages::ReadHistory;
use crate::findings::parse_revision;
use crate::{Error, Journal};

/// Limit outgoing preview text separately from targeted follow-up reads.
const INITIAL_BYTES: usize = 768;
/// Cap a single follow-up, including a continuation in either direction.
const FOLLOWUP_BYTES: usize = 2048;
/// Shared allowance for startup, successful reads, repeats and gaps.
const MAX_EVIDENCE_READS: u8 = 12;

/// One current public Finding, its approved settings, and Journal watermark.
#[derive(FromRow)]
struct Scope {
    result: Json<CheckResult>,
    is_write_check: bool,
    is_state_check: bool,
    settings: Json<InvestigationSettings>,
    through: i64,
    prepared: bool,
    model_use_position: Option<i64>,
    task_result_position: Option<i64>,
}

/// Fixed knowledge and the verified exposure already available at that cut.
#[derive(Clone, Copy)]
struct EvidenceCut {
    through: JournalPosition,
    model_use_position: Option<i64>,
    task_result_position: Option<i64>,
}

/// A trusted caller's prepared evidence scope for exactly one Finding.
/// The peer can cite only passages issued during this connection. It cannot
/// alter an independent judgment, dispatch a job or authorize native actions.
pub struct Investigation {
    journal: Journal,
    finding: FindingRef,
    round: i16,
    cut: EvidenceCut,
    remaining_reads: u8,
    history: ReadHistory,
    comparisons: Vec<PublishedResult>,
    comparisons_truncated: bool,
    repair_experiment: Option<uuid::Uuid>,
    started: bool,
}

impl Journal {
    /// Assemble only the operator's selected initial evidence at the current cut.
    ///
    /// # Errors
    /// Rejects invalid credentials or references. A public Finding without
    /// applicable Analyst settings returns no preview.
    pub async fn preview_investigation(
        &self,
        token: &str,
        finding: &FindingRef,
    ) -> Result<Option<InvestigationPreview>, Error> {
        self.authorize_read(token)?;
        let Some(scope) = self.investigation_scope(finding).await? else {
            return Ok(None);
        };
        Ok(Some(
            self.investigation_preview(finding, scope.cut()?, scope)
                .await?,
        ))
    }

    /// Record one explicit local preparation. This never starts a model turn.
    ///
    /// # Errors
    /// Rejects invalid credentials and unavailable or superseded settings.
    pub async fn prepare_investigation(
        &self,
        token: &str,
        finding: &FindingRef,
        request: &InvestigationPreparation,
    ) -> Result<InvestigationPreview, Error> {
        self.authorize_read(token)?;
        let revision = parse_revision(&finding.revision)?;
        let scope = self
            .investigation_scope(finding)
            .await?
            .ok_or(Error::NotFound)?;
        let task = if let Some(target) = &request.task_result {
            let task = self
                .investigation_tasks(revision, scope.through, Some(target), None)
                .await?
                .pop()
                .ok_or(Error::InvalidEvidenceRequest)?;
            let cut = EvidenceCut {
                model_use_position: Some(task.context_position),
                task_result_position: Some(task.result_position),
                through: task
                    .through
                    .to_string()
                    .try_into()
                    .map_err(|_| Error::InvalidEvidenceRequest)?,
            };
            if self
                .recorded_field(finding, &scope, cut, Kind::TaskAnswer)
                .await?
                .is_none()
            {
                return Err(Error::InvalidEvidenceRequest);
            }
            Some(task)
        } else {
            None
        };
        sqlx::query(
            "INSERT INTO finding_investigations
                (finding_revision, task_result_position, task_context_position, task_through)
             SELECT f.revision, $3, $4, $5 FROM public_finding_revisions f
             WHERE f.finding_id = $1 AND f.revision = $2 AND f.current
             ON CONFLICT DO NOTHING",
        )
        .bind(&finding.id)
        .bind(revision)
        .bind(task.as_ref().map(|task| task.result_position))
        .bind(task.as_ref().map(|task| task.context_position))
        .bind(task.as_ref().map(|task| task.through))
        .execute(&self.pool)
        .await?;
        let preview = self
            .preview_investigation(token, finding)
            .await?
            .filter(|preview| preview.prepared)
            .ok_or(Error::NotFound)?;
        if preview.focused_task.as_ref().map(|task| &task.result) != request.task_result.as_ref() {
            return Err(Error::Conflict);
        }
        Ok(preview)
    }

    /// Open one prepared investigation for a trusted local Analyst launcher.
    /// The scope fixes the current Journal cut until this connection ends.
    /// A revision requires a rejected first proposal with readable evidence.
    ///
    /// # Errors
    /// Rejects invalid credentials or a Finding without current preparation.
    pub async fn open_investigation(
        &self,
        token: &str,
        finding: FindingRef,
        round: i16,
    ) -> Result<Investigation, Error> {
        self.authorize_read(token)?;
        if !matches!(round, 1..=crate::experiments::attempts::REPAIR_REVISION) {
            return Err(Error::InvalidEvidenceRequest);
        }
        let scope = self
            .investigation_scope(&finding)
            .await?
            .filter(|scope| scope.prepared)
            .ok_or(Error::NotFound)?;
        let (comparisons, comparisons_truncated) = self.published_results(&finding).await?;
        let mut investigation = Investigation {
            journal: self.clone(),
            finding,
            round,
            cut: scope.cut()?,
            remaining_reads: MAX_EVIDENCE_READS,
            history: ReadHistory::default(),
            comparisons,
            comparisons_truncated,
            repair_experiment: None,
            started: false,
        };
        investigation.revision_feedback().await?;
        investigation.repair_experiment = investigation
            .repair_feedback()
            .await?
            .map(|(experiment, _)| experiment);
        Ok(investigation)
    }

    /// Resolve one eligible public Finding without loading any evidence body.
    async fn investigation_scope(&self, finding: &FindingRef) -> Result<Option<Scope>, Error> {
        let revision = parse_revision(&finding.revision)?;
        Ok(sqlx::query_as(
            "SELECT f.result, b.registered_check IN ('source_fidelity', 'state_transition') AS is_write_check,
                    b.registered_check = 'state_transition' AS is_state_check,
                    b.investigation_settings AS settings,
                    COALESCE(work.task_through, cursor.position) AS through,
                    work.finding_revision IS NOT NULL AS prepared, work.task_result_position,
                    COALESCE(work.task_context_position, witness.context_position) AS model_use_position
             FROM public_finding_revisions f
             JOIN check_registrations r ON r.registration_id = f.finding_id
             JOIN check_bindings b ON b.approval_id = r.approval_id
             CROSS JOIN journal_cursor cursor
             LEFT JOIN finding_investigations work ON work.finding_revision = f.revision
             LEFT JOIN finding_use_signals witness ON witness.finding_revision = f.revision
             WHERE f.finding_id = $1 AND f.revision = $2 AND f.current",
        )
        .bind(&finding.id)
        .bind(revision)
        .fetch_optional(&self.pool)
        .await?)
    }

    /// Include just the requested initial fields, with a gap for each unavailable choice.
    async fn investigation_preview(
        &self,
        finding: &FindingRef,
        cut: EvidenceCut,
        scope: Scope,
    ) -> Result<InvestigationPreview, Error> {
        let mut initial_evidence = Vec::new();
        for kind in scope.starting_fields() {
            let document = self.recorded_field(finding, &scope, cut, kind).await?;
            let mut evidence = InvestigationEvidence {
                kind,
                event: None,
                text: None,
                truncated: false,
            };
            if let Some(document) = document {
                document.fill_preview(&mut evidence, INITIAL_BYTES);
            }
            initial_evidence.push(evidence);
        }
        let revision = parse_revision(&finding.revision)?;
        let focused_task = if let Some(position) = cut.task_result_position {
            self.investigation_tasks(revision, cut.through.get(), None, Some(position))
                .await?
                .pop()
                .map(Into::into)
        } else {
            None
        };
        let available_tasks = if scope.prepared {
            Vec::new()
        } else {
            self.investigation_tasks(revision, cut.through.get(), None, None)
                .await?
                .into_iter()
                .map(Into::into)
                .collect()
        };
        Ok(InvestigationPreview {
            finding: finding.clone(),
            question: scope.question()?,
            through: cut.through,
            prepared: scope.prepared,
            focused_task,
            available_tasks,
            initial_evidence,
        })
    }
}

impl Scope {
    /// Derive the same bounded handoff for preview and the admitted peer.
    fn starting_fields(&self) -> Vec<Kind> {
        let mut fields: Vec<Kind> = self
            .settings
            .initial_evidence
            .iter()
            .copied()
            .map(Into::into)
            .collect();
        if self.task_result_position.is_some() {
            if !fields.contains(&Kind::ModelUse) {
                fields.push(Kind::ModelUse);
            }
            fields.extend([Kind::TaskInput, Kind::TaskAnswer]);
        }
        fields
    }

    fn question(&self) -> Result<String, Error> {
        let mut question = self
            .settings
            .question
            .clone()
            .ok_or(Error::InvalidEvidenceRequest)?;
        if self.task_result_position.is_some() {
            question.push_str(" Start from the selected task. Cite its recorded input, the memory in the submitted model input, and the recorded answer. Preserve the recorded question verbatim as the affected task when it can be replayed.");
        }
        Ok(question)
    }

    /// Bind the current Journal watermark and the witness present at this read.
    fn cut(&self) -> Result<EvidenceCut, Error> {
        let through = JournalPosition::try_from(self.through.to_string())
            .map_err(|_| Error::InvalidEvidenceRequest)?;
        Ok(EvidenceCut {
            through,
            model_use_position: self.model_use_position,
            task_result_position: self.task_result_position,
        })
    }
}
