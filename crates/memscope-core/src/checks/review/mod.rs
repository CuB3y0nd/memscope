//! Authorize an independent review and verify its decision against the original evidence.

pub(crate) mod publication;
pub(in crate::checks) mod workbench;

use memscope_protocol::check::review::VerifiedCheck;
use memscope_protocol::check::{
    ApprovedReference, BoundReference, CheckOutcome, CheckPreset, CheckPreview, CheckRef,
    CheckRegistration, CheckResult, CheckStatus, PrepareCheck, ReviewUncertainty, SemanticRequest,
};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::observation::Observation;
use serde::Serialize;
use sqlx::{FromRow, PgConnection, PgPool, types::Json};

use super::access::CheckActor;
use super::administration::{
    Binding, CheckAdministration, CheckError, binding, position, subject, valid_text,
};
use super::profile::METHOD_VERSION;
use super::qualification::QualifiedCheck;
use super::reference;
use super::registration::{Selection, check_input, result};

/// Owner-only semantic workload for the frozen attempted check.
#[derive(Serialize)]
pub struct PendingCheck {
    /// Durable work identity.
    pub job_id: String,
    /// Exact approved check revision.
    pub check: CheckRef,
    /// Authorized observation selected for this check.
    pub subject: EventRef,
    /// Committed evidence boundary fixed by Core.
    pub through: memscope_protocol::evidence::JournalPosition,
    /// Exact independent reference data behind the selected input.
    pub data: Option<memscope_protocol::check::CheckInputDataRef>,
    /// Digest binding the complete predicate list to the approved selection.
    pub request_sha256: String,
    /// Exact ordered predicates with original data slots.
    pub requests: Vec<SemanticRequest>,
}

/// Job identity and the exact inputs originally chosen by Core.
#[derive(FromRow)]
struct Job {
    /// Assigned immutable result ID.
    attempt_id: String,
    /// Logical registration used by the exact public preview.
    registration_id: String,
    /// Approved binding identity.
    approval_id: String,
    /// Approved binding revision.
    approval_revision: i64,
    /// Original source.
    source_id: String,
    /// Original event.
    event_id: String,
    /// Fixed committed evidence boundary.
    through: i64,
    /// Creation that qualified a different native record for this review.
    basis_position: Option<i64>,
    /// Applicable data and its fixed revision.
    input_id: Option<String>,
    /// Input revision, when bound.
    input_revision: Option<i64>,
    /// Independently verified scope for the native response.
    recall_complete: bool,
    /// Fingerprint of the pending demands.
    request_digest: Vec<u8>,
    /// The completed result, when present.
    result: Option<Json<CheckResult>>,
}

impl CheckAdministration {
    /// Refresh an owner-authorized pending job and freeze the actual text handed to evaluation.
    ///
    /// # Errors
    /// Denies a revoked approval, concluded work or changed evidence.
    pub async fn pending(&self, job_id: &str) -> Result<PendingCheck, CheckError> {
        let mut tx = self.pool.begin().await?;
        pending(&mut tx, &self.actor, job_id).await
    }

    /// Verify an explicit independent judgment and store the original check result.
    ///
    /// # Errors
    /// Denies stale or unsupported judgments, revoked bindings and unknown jobs.
    pub async fn verify(
        &self,
        job_id: &str,
        verified: VerifiedCheck,
    ) -> Result<CheckResult, CheckError> {
        verify(&self.pool, &self.actor, job_id, verified).await
    }
}

/// Read a pending check on an already scoped owner connection.
pub(crate) async fn owner_pending(
    tx: &mut PgConnection,
    id: &str,
) -> Result<PendingCheck, CheckError> {
    let actor = CheckActor::owner("experiment owner".into());
    pending(tx, &actor, id).await
}

async fn pending(
    tx: &mut PgConnection,
    actor: &CheckActor,
    id: &str,
) -> Result<PendingCheck, CheckError> {
    let job = load_job(tx, id).await?;
    if job.result.is_some() {
        return Err(CheckError::Conflict);
    }
    let (selection, approved, event, data) = job.evidence(tx, actor, false).await?;
    let check = selection
        .resolve(
            tx,
            &approved,
            &event,
            data.as_ref(),
            Some(job.recall_complete),
        )
        .await?;
    let digest = job.digest(&selection, &check)?;
    let requests = check.into_requests();
    Ok(PendingCheck {
        job_id: id.to_owned(),
        check: selection.check,
        subject: selection.subject,
        through: position(selection.through)?,
        data: data.map(|reference| reference.data),
        request_sha256: digest,
        requests,
    })
}

/// Resolve the original request again under its binding lock. Replaying the
/// identical proof is safe, while a second reviewer cannot replace it.
async fn verify(
    pool: &PgPool,
    actor: &CheckActor,
    job_id: &str,
    verified: VerifiedCheck,
) -> Result<CheckResult, CheckError> {
    let mut tx = pool.begin().await?;
    let job = load_job(&mut tx, job_id).await?;
    let (selection, approved, event, data) = job.evidence(&mut tx, actor, true).await?;
    let job = load_job(&mut tx, job_id).await?;
    let check = selection
        .resolve(
            &mut tx,
            &approved,
            &event,
            data.as_ref(),
            Some(job.recall_complete),
        )
        .await?;
    if verified.request_sha256 != job.digest(&selection, &check)? {
        return Err(CheckError::InvalidJudgment);
    }
    if !actor.owner {
        workbench::validate(&check, &verified)?;
    }
    let proof = serde_json::json!({
        "reviewer": actor.principal,
        "method": "independent_review",
        "method_version": METHOD_VERSION,
        "verification": verified,
    });
    if let Some(Json(existing)) = job.result {
        let stored: Json<serde_json::Value> =
            sqlx::query_scalar("SELECT proof FROM check_attempts WHERE attempt_id = $1")
                .bind(&job.attempt_id)
                .fetch_one(&mut *tx)
                .await?;
        if stored.0 == proof {
            return Ok(existing);
        }
        return Err(CheckError::Conflict);
    }
    let decision = check.decide(&verified.decisions)?;
    let mut result = result(&job.attempt_id, &selection, &approved, decision)?;
    if let Some(explanation) = verified.publication {
        if approved.private
            || (!explanation.concerns.is_empty()
                && !matches!(
                    approved.registered_question.0,
                    memscope_protocol::check::CheckQuestion::Preset
                ))
            || !check.matches_publication(&explanation)
        {
            return Err(CheckError::InvalidJudgment);
        }
        match result.outcome {
            CheckOutcome::Violated => {}
            CheckOutcome::Inconclusive if actor.owner && explanation.concerns.is_empty() => {
                let (headline, detail) = explanation
                    .reason
                    .split_once('\n')
                    .filter(|(headline, detail)| {
                        valid_text(headline, 96) && valid_text(detail, 512)
                    })
                    .ok_or(CheckError::InvalidJudgment)?;
                let stored_excerpt = explanation
                    .write_excerpt
                    .ok_or(CheckError::InvalidJudgment)?;
                if explanation.source_excerpts.is_empty() {
                    return Err(CheckError::InvalidJudgment);
                }
                result.uncertainty = Some(ReviewUncertainty {
                    headline: headline.to_owned(),
                    explanation: detail.to_owned(),
                    stored_excerpt,
                    source_excerpts: explanation
                        .source_excerpts
                        .into_iter()
                        .map(|quote| quote.text)
                        .collect(),
                });
            }
            _ => return Err(CheckError::InvalidJudgment),
        }
    }
    sqlx::query("UPDATE check_attempts SET result = $2, proof = $3 WHERE attempt_id = $1")
        .bind(&job.attempt_id)
        .bind(Json(&result))
        .bind(Json(proof))
        .execute(&mut *tx)
        .await?;
    crate::findings::record(&mut tx, &result, approved.private).await?;
    tx.commit().await?;
    Ok(result)
}

/// Resolve one durable job without accepting text or decisions from browser data.
async fn load_job(tx: &mut PgConnection, id: &str) -> Result<Job, CheckError> {
    sqlx::query_as(
        "SELECT a.attempt_id, r.registration_id, r.approval_id, b.revision AS approval_revision, r.source_id, r.event_id, a.through,
                a.input_id, a.input_revision, a.recall_complete, a.request_digest, a.result, r.basis_position
         FROM check_attempts a JOIN check_registrations r USING (registration_id)
         JOIN check_bindings b USING (approval_id) WHERE a.job_id = $1",
    ).bind(id).fetch_optional(tx).await?.ok_or(CheckError::NotFound)
}

/// Read the exact public queue job, even when another notice later rechecks its subject.
pub(super) async fn preview_job(
    tx: &mut PgConnection,
    request: &PrepareCheck,
    approved: &Binding,
    id: &str,
) -> Result<(CheckRegistration, CheckPreview, Option<BoundReference>), CheckError> {
    let job = load_job(tx, id).await?;
    let selection = job.selection();
    if approved.private || selection.check != request.check || selection.subject != request.subject
    {
        return Err(CheckError::NotFound);
    }
    let observation = subject(
        tx,
        approved,
        &selection.subject,
        selection.through,
        selection.basis_position,
    )
    .await?;
    let data = match &selection.input {
        Some(input) => {
            Some(reference::bound(tx, &selection.check, &selection.subject, input).await?)
        }
        None => None,
    };
    let preview = selection
        .resolve(
            tx,
            approved,
            &observation,
            data.as_ref(),
            Some(job.recall_complete),
        )
        .await?
        .preview()?;
    let check_id = job.result.map(|_| job.attempt_id);
    let reference = selection
        .input
        .clone()
        .zip(data)
        .map(|(input, reference)| BoundReference { input, reference });
    let status = if check_id.is_some() {
        CheckStatus::Evaluated
    } else {
        CheckStatus::Pending
    };
    Ok((
        CheckRegistration {
            id: job.registration_id,
            input: selection.input,
            check_id,
            job_id: Some(id.to_owned()),
            status,
        },
        preview,
        reference,
    ))
}

impl Job {
    fn selection(&self) -> Selection {
        Selection {
            check: CheckRef {
                id: self.approval_id.clone(),
                revision: self.approval_revision.to_string(),
            },
            subject: EventRef {
                source_id: self.source_id.clone(),
                event_id: self.event_id.clone(),
            },
            through: self.through,
            basis_position: self.basis_position,
            input: check_input(self.input_id.clone(), self.input_revision),
        }
    }

    /// Reauthorize and resolve the original check, event and approved input revision.
    async fn evidence(
        &self,
        tx: &mut PgConnection,
        actor: &CheckActor,
        lock: bool,
    ) -> Result<(Selection, Binding, Observation, Option<ApprovedReference>), CheckError> {
        let selection = self.selection();
        let approved = binding(tx, actor, &selection.check, lock).await?;
        if !actor.owner
            && (approved.profile.preset != CheckPreset::SourceFidelity
                || approved.superseded_through.is_some()
                || selection.input.is_some())
        {
            return Err(CheckError::NotFound);
        }
        let event = subject(
            tx,
            &approved,
            &selection.subject,
            selection.through,
            selection.basis_position,
        )
        .await?;
        let data = match &selection.input {
            Some(input) => {
                Some(reference::bound(tx, &selection.check, &selection.subject, input).await?)
            }
            None => None,
        };
        Ok((selection, approved, event, data))
    }

    /// Reject changed evidence or requests before dispatch or result storage.
    fn digest(
        &self,
        selection: &Selection,
        check: &QualifiedCheck<'_>,
    ) -> Result<String, CheckError> {
        let digest = selection.review_digest(check.evidence_digest()?, check.requests())?;
        if self.request_digest != digest {
            return Err(CheckError::InvalidJudgment);
        }
        Ok(digest.iter().map(|byte| format!("{byte:02x}")).collect())
    }
}
