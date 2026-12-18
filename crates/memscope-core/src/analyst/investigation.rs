//! Prepare local Analyst evidence and follow verified relations at one fixed cut.

use memscope_protocol::check::CheckResult;
use memscope_protocol::evidence::{EventRef, JournalPosition};
use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::{
    InvestigationEvidence, InvestigationEvidenceKind, InvestigationPreview, InvestigationSettings,
    ReadInvestigationEvidence,
};
use sqlx::{FromRow, types::Json};

use crate::findings::parse_revision;
use crate::{Error, Journal};

/// Limit outgoing preview text separately from targeted follow-up reads.
const INITIAL_BYTES: usize = 768;
const FOLLOWUP_BYTES: usize = 2048;
const MAX_EVIDENCE_READS: u8 = 12;

/// One current public Finding, its approved settings, and Journal watermark.
#[derive(FromRow)]
struct Scope {
    result: Json<CheckResult>,
    settings: Json<InvestigationSettings>,
    through: i64,
    prepared: bool,
    model_use_position: Option<i64>,
}

/// Fixed knowledge and the verified exposure already available at that cut.
#[derive(Clone, Copy)]
struct EvidenceCut {
    through: JournalPosition,
    model_use_position: Option<i64>,
}

/// A trusted caller's prepared evidence scope for exactly one Finding.
/// The MCP peer supplies only an evidence kind and the gap it needs to answer.
pub struct Investigation {
    journal: Journal,
    finding: FindingRef,
    cut: EvidenceCut,
    remaining_reads: u8,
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
    ) -> Result<InvestigationPreview, Error> {
        self.authorize_read(token)?;
        let revision = parse_revision(&finding.revision)?;
        sqlx::query(
            "INSERT INTO finding_investigations (finding_revision)
             SELECT f.revision FROM public_finding_revisions f
             JOIN check_registrations r ON r.registration_id = f.finding_id
             JOIN check_bindings b ON b.approval_id = r.approval_id
             WHERE f.finding_id = $1 AND f.revision = $2 AND f.current

             ON CONFLICT DO NOTHING",
        )
        .bind(&finding.id)
        .bind(revision)
        .execute(&self.pool)
        .await?;
        self.preview_investigation(token, finding)
            .await?
            .filter(|preview| preview.prepared)
            .ok_or(Error::NotFound)
    }

    /// Open a prepared read-only scope for a trusted local Analyst launcher.
    /// The scope fixes the current Journal cut until this connection ends.
    ///
    /// # Errors
    /// Rejects invalid credentials or a Finding without current preparation.
    pub async fn open_investigation(
        &self,
        token: &str,
        finding: FindingRef,
    ) -> Result<Investigation, Error> {
        self.authorize_read(token)?;
        let scope = self
            .investigation_scope(&finding)
            .await?
            .filter(|scope| scope.prepared)
            .ok_or(Error::NotFound)?;
        Ok(Investigation {
            journal: self.clone(),
            finding,
            cut: scope.cut()?,
            remaining_reads: MAX_EVIDENCE_READS,
        })
    }

    /// Resolve one eligible public Finding without loading any evidence body.
    async fn investigation_scope(&self, finding: &FindingRef) -> Result<Option<Scope>, Error> {
        let revision = parse_revision(&finding.revision)?;
        Ok(sqlx::query_as(
            "SELECT f.result, b.investigation_settings AS settings, cursor.position AS through,
                    work.finding_revision IS NOT NULL AS prepared, witness.context_position AS model_use_position
             FROM public_finding_revisions f
             JOIN check_registrations r ON r.registration_id = f.finding_id
             JOIN check_bindings b ON b.approval_id = r.approval_id
             CROSS JOIN journal_cursor cursor
             LEFT JOIN finding_investigations work ON work.finding_revision = f.revision
             LEFT JOIN finding_use_signals witness ON witness.finding_revision = f.revision
             WHERE f.finding_id = $1 AND f.revision = $2 AND f.current
",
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
        let mut initial_evidence = Vec::with_capacity(scope.settings.initial_evidence.len());
        for kind in scope.settings.initial_evidence.iter().copied() {
            initial_evidence.push(
                self.investigation_evidence(finding, &scope.result, cut, kind, INITIAL_BYTES)
                    .await?,
            );
        }
        Ok(InvestigationPreview {
            finding: FindingRef {
                id: finding.id.clone(),
                revision: finding.revision.clone(),
            },
            question: scope
                .settings
                .0
                .question
                .ok_or(Error::InvalidEvidenceRequest)?,
            through: cut.through,
            prepared: scope.prepared,
            initial_evidence,
        })
    }

    /// Resolve one typed relation from the checked write; no freeform search.
    async fn investigation_evidence(
        &self,
        finding: &FindingRef,
        result: &CheckResult,
        cut: EvidenceCut,
        kind: InvestigationEvidenceKind,
        budget: usize,
    ) -> Result<InvestigationEvidence, Error> {
        let mut evidence = InvestigationEvidence {
            kind,
            event: None,
            text: None,
            truncated: false,
        };
        match kind {
            InvestigationEvidenceKind::StoredMemory => {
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
                if let Some(body) = body {
                    set_evidence(&mut evidence, result.subject.clone(), &body, None, budget);
                }
            }
            InvestigationEvidenceKind::SourceMessage => {
                let (_, current, review) = self
                    .finding_review(&self.read_token, &finding.id, &finding.revision)
                    .await?;
                if !current {
                    return Err(Error::NotFound);
                }
                if let Some((event, message, quote)) =
                    review.as_ref().and_then(|review| review.source_message())
                {
                    set_evidence(&mut evidence, event.clone(), message, Some(quote), budget);
                }
            }
            InvestigationEvidenceKind::ModelUse => {
                let Some(position) = cut.model_use_position else {
                    return Ok(evidence);
                };
                let used: Option<(String, String, String)> = sqlx::query_as(
                    "SELECT context.source_id, context.event_id, fragment.value #>> '{injected,text}'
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
                if let Some((source_id, event_id, body)) = used {
                    set_evidence(
                        &mut evidence,
                        EventRef {
                            source_id,
                            event_id,
                        },
                        &body,
                        None,
                        budget,
                    );
                }
            }
        }
        Ok(evidence)
    }
}

impl Scope {
    /// Bind the current Journal watermark and the witness present at this read.
    fn cut(&self) -> Result<EvidenceCut, Error> {
        let through = JournalPosition::try_from(self.through.to_string())
            .map_err(|_| Error::InvalidEvidenceRequest)?;
        Ok(EvidenceCut {
            through,
            model_use_position: self.model_use_position,
        })
    }
}

/// Bound outgoing bytes while keeping the approved source quote in the window.
fn set_evidence(
    evidence: &mut InvestigationEvidence,
    event: EventRef,
    text: &str,
    quote: Option<&str>,
    budget: usize,
) {
    let start = quote
        .and_then(|value| {
            text.find(value).map(|start| {
                let spare = budget.saturating_sub(value.len());
                text.floor_char_boundary(start.saturating_sub(spare / 2))
            })
        })
        .filter(|_| text.len() > budget)
        .unwrap_or(0);
    let end = text.floor_char_boundary((start + budget).min(text.len()));
    evidence.event = Some(event);
    evidence.text = Some(text[start..end].into());
    evidence.truncated = start != 0 || end < text.len();
}

impl Investigation {
    /// Read the same initial evidence as Workbench, pinned for this connection.
    ///
    /// # Errors
    /// Reports revoked preparation or unavailable Journal storage.
    pub async fn initial(&mut self) -> Result<InvestigationPreview, Error> {
        self.charge_read()?;
        let scope = self.current_scope().await?;
        self.journal
            .investigation_preview(&self.finding, self.cut, scope)
            .await
    }

    /// Answer one concrete gap using the exact admitted Finding and cut.
    ///
    /// # Errors
    /// Rejects empty or oversized questions, exhausted scope budgets, revoked
    /// approvals, or storage failures. Missing relations remain explicit gaps.
    pub async fn read(
        &mut self,
        request: ReadInvestigationEvidence,
    ) -> Result<InvestigationEvidence, Error> {
        if request.question.trim().is_empty() || request.question.len() > 512 {
            return Err(Error::InvalidEvidenceRequest);
        }
        self.charge_read()?;
        let scope = self.current_scope().await?;
        self.journal
            .investigation_evidence(
                &self.finding,
                &scope.result,
                self.cut,
                request.kind,
                FOLLOWUP_BYTES,
            )
            .await
    }

    /// Enforce the same local read limit for startup requests and follow-ups.
    fn charge_read(&mut self) -> Result<(), Error> {
        self.remaining_reads = self
            .remaining_reads
            .checked_sub(1)
            .ok_or(Error::ContentBudgetExceeded)?;
        Ok(())
    }

    /// Recheck current approval before every read without advancing the evidence cut.
    async fn current_scope(&self) -> Result<Scope, Error> {
        self.journal
            .investigation_scope(&self.finding)
            .await?
            .filter(|scope| scope.prepared)
            .ok_or(Error::NotFound)
    }
}
