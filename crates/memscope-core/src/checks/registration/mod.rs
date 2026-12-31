//! Register a selected subject and freeze its exact evidence and durable receipt.

mod continuous;
mod import;
mod selected;

use super::submission::fingerprint;
use memscope_protocol::check::{
    ApprovedReference, CheckInputRef, CheckMode, CheckRef, CheckRegistration, CheckResult,
    CheckStatus, SemanticRequest,
};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::observation::Observation;
use serde::Serialize;
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection};
use uuid::Uuid;

use super::access::CheckActor;
use super::administration::{Binding, CheckError, position};
use super::profile::METHOD_VERSION;
use super::qualification::{Decision, QualifiedCheck, SubjectEvidence};

/// A check revision fixed to its exact observed event, authorization and input.
#[derive(Serialize)]
pub(super) struct Selection {
    /// Approved binding.
    pub(super) check: CheckRef,
    /// Actual subject.
    pub(super) subject: EventRef,
    /// Core-selected committed Journal cut.
    pub(super) through: i64,
    /// Native creation that warrants rechecking a distinct earlier version.
    pub(super) basis_position: Option<i64>,
    /// Applicable independent input, if available.
    pub(super) input: Option<CheckInputRef>,
}

impl Selection {
    /// Bind every predicate to this exact selection and its resolved evidence.
    pub(super) fn review_digest(
        &self,
        evidence_digest: [u8; 32],
        requests: &[SemanticRequest],
    ) -> Result<[u8; 32], CheckError> {
        fingerprint(&(self, evidence_digest, requests))
    }

    /// Read at exactly this registration's knowledge and independent input revisions.
    pub(super) async fn resolve<'a>(
        &'a self,
        tx: &mut PgConnection,
        approved: &'a Binding,
        observation: &'a Observation,
        data: Option<&'a ApprovedReference>,
        stored_recall: Option<bool>,
    ) -> Result<QualifiedCheck<'a>, CheckError> {
        let scope = SubjectEvidence {
            subject: &self.subject,
            through: self.through,
            basis_position: self.basis_position,
            observation,
            input: self.input.as_ref(),
            data,
        };
        QualifiedCheck::resolve(
            tx,
            approved.profile,
            &approved.registered_question,
            scope,
            stored_recall,
        )
        .await
    }
}

/// Public registration fields and their storage identity for idempotency.
#[derive(FromRow)]
pub(super) struct Attempt {
    /// Immutable attempt ID, exposed as CheckId only after evaluation.
    attempt_id: String,
    /// Logical check and subject identity.
    registration_id: String,
    /// Current selected revision may have no input.
    input_id: Option<String>,
    /// Revision of the bound input.
    input_revision: Option<i64>,
    /// Pending independent work.
    job_id: Option<String>,
    /// A completed attempt retains its original result.
    evaluated: bool,
}

impl Attempt {
    /// Build a receipt without exposing pending text, evaluator or hidden data.
    pub(super) fn receipt(&self) -> CheckRegistration {
        CheckRegistration {
            id: self.registration_id.clone(),
            input: check_input(self.input_id.clone(), self.input_revision),
            check_id: self.evaluated.then(|| self.attempt_id.clone()),
            job_id: self.job_id.clone(),
            status: if self.evaluated {
                CheckStatus::Evaluated
            } else {
                CheckStatus::Pending
            },
        }
    }
}

/// Bind a recorded data revision without guessing a missing partial identity.
pub(super) fn check_input(id: Option<String>, revision: Option<i64>) -> Option<CheckInputRef> {
    id.zip(revision).map(|(id, revision)| CheckInputRef {
        id,
        revision: revision.to_string(),
    })
}

/// Recover the original submission after checking current authority.
pub(super) async fn submission(
    tx: &mut PgConnection,
    actor: &CheckActor,
    request_id: Uuid,
    fingerprint: &[u8],
) -> Result<Option<CheckRegistration>, CheckError> {
    let stored: Option<(Vec<u8>, String)> = sqlx::query_as(
        "SELECT fingerprint, attempt_id FROM check_submissions WHERE actor = $1 AND request_id = $2",
    ).bind(&actor.principal).bind(request_id).fetch_optional(&mut *tx).await?;
    let Some((digest, id)) = stored else {
        return Ok(None);
    };
    if digest != fingerprint {
        return Err(CheckError::Conflict);
    }
    let attempt = sqlx::query_as::<_, Attempt>(
        "SELECT attempt_id, registration_id, input_id, input_revision, job_id, result IS NOT NULL AS evaluated
         FROM check_attempts WHERE attempt_id = $1",
    ).bind(id).fetch_one(tx).await?;
    Ok(Some(attempt.receipt()))
}

/// Keep the receipt in the same transaction as approval and registration.
pub(super) async fn record_submission(
    tx: &mut PgConnection,
    actor: &CheckActor,
    id: Uuid,
    fingerprint: &[u8],
    attempt: &Attempt,
) -> Result<(), CheckError> {
    sqlx::query("INSERT INTO check_submissions VALUES ($1, $2, $3, $4)")
        .bind(&actor.principal)
        .bind(id)
        .bind(fingerprint)
        .bind(&attempt.attempt_id)
        .execute(tx)
        .await?;
    Ok(())
}

/// Read the latest registration for a previously authorized check and subject.
pub(super) async fn latest(
    tx: &mut PgConnection,
    check: &CheckRef,
    subject: &EventRef,
) -> Result<Option<CheckRegistration>, CheckError> {
    let attempt = sqlx::query_as::<_, Attempt>(
        "SELECT a.attempt_id, a.registration_id, a.input_id, a.input_revision, a.job_id, a.result IS NOT NULL AS evaluated
         FROM check_registrations r JOIN check_attempts a USING (registration_id)
         WHERE r.approval_id = $1 AND r.source_id = $2 AND r.event_id = $3
           AND r.basis_position IS NULL
         ORDER BY a.input_revision DESC NULLS LAST, a.created_at DESC, a.attempt_id DESC LIMIT 1",
    ).bind(&check.id).bind(&subject.source_id).bind(&subject.event_id).fetch_optional(tx).await?;
    Ok(attempt.map(|attempt| attempt.receipt()))
}

/// Register the actual subject before running the pure evaluator.
/// An existing input revision keeps its selected attempt and result.
pub(super) async fn register(
    tx: &mut PgConnection,
    actor: &CheckActor,
    selection: &Selection,
    approved: &Binding,
    observation: &Observation,
    data: Option<&ApprovedReference>,
) -> Result<Attempt, CheckError> {
    sqlx::query(
        "INSERT INTO check_registrations (registration_id, approval_id, source_id, event_id, selected_by, basis_position)
         VALUES ($1, $2, $3, $4, $5, $6)
         ON CONFLICT (approval_id, source_id, event_id, basis_position) DO NOTHING",
    ).bind(Uuid::new_v4().to_string()).bind(&selection.check.id).bind(&selection.subject.source_id)
        .bind(&selection.subject.event_id).bind(&actor.principal).bind(selection.basis_position)
        .execute(&mut *tx).await?;
    let registration: String = sqlx::query_scalar(
        "SELECT registration_id FROM check_registrations
         WHERE approval_id = $1 AND source_id = $2 AND event_id = $3
           AND basis_position IS NOT DISTINCT FROM $4",
    )
    .bind(&selection.check.id)
    .bind(&selection.subject.source_id)
    .bind(&selection.subject.event_id)
    .bind(selection.basis_position)
    .fetch_one(&mut *tx)
    .await?;
    let input = selection.input.as_ref();
    let revision = input
        .map(|input| input.revision.parse::<i64>())
        .transpose()
        .map_err(|_| CheckError::Invalid)?;
    let check = selection
        .resolve(tx, approved, observation, data, None)
        .await?;
    let evidence_digest = check.evidence_digest()?;
    let existing = sqlx::query_as::<_, Attempt>(
        "SELECT attempt_id, registration_id, input_id, input_revision, job_id, result IS NOT NULL AS evaluated
         FROM check_attempts WHERE registration_id = $1
           AND input_id IS NOT DISTINCT FROM $2 AND input_revision IS NOT DISTINCT FROM $3
           AND evidence_digest IS NOT DISTINCT FROM $4",
    ).bind(&registration).bind(input.map(|input| &input.id)).bind(revision)
        .bind(evidence_digest.as_slice())
        .fetch_optional(&mut *tx).await?;
    if let Some(existing) = existing {
        return Ok(existing);
    }
    if approved.mode() == CheckMode::Continuous
        && approved.superseded_through.is_none()
        && let Some(event_id) = check.unresolved_extraction()
    {
        // Probe once after commit, even if the source's own signal was already
        // consumed while this registration was being made. No periodic rescan.
        sqlx::query(
            "WITH waiting AS (
                 UPDATE check_registrations SET awaiting_extraction = $2
                 WHERE registration_id = $1 RETURNING source_id, awaiting_extraction
             )
             INSERT INTO check_source_changes (source_id, event_id)
             SELECT source_id, awaiting_extraction FROM waiting",
        )
        .bind(&registration)
        .bind(event_id)
        .execute(&mut *tx)
        .await?;
    }
    let request_digest = (!check.requests().is_empty())
        .then(|| selection.review_digest(evidence_digest, check.requests()))
        .transpose()?;
    let attempt_id = Uuid::new_v4().to_string();
    let job_id = request_digest.as_ref().map(|_| Uuid::new_v4().to_string());
    let result = if request_digest.is_none() {
        Some(result(
            &attempt_id,
            selection,
            approved,
            check.decide(&[])?,
        )?)
    } else {
        None
    };
    sqlx::query(
        "INSERT INTO check_attempts
            (attempt_id, registration_id, input_id, input_revision, through, recall_complete, request_digest, result, job_id, evidence_digest)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)",
    ).bind(&attempt_id).bind(&registration).bind(input.map(|input| &input.id)).bind(revision)
        .bind(selection.through).bind(check.recall_complete()).bind(request_digest.as_ref().map(|digest| digest.as_slice()))
        .bind(result.as_ref().map(Json)).bind(&job_id).bind(evidence_digest.as_slice()).execute(&mut *tx).await?;
    if let Some(result) = &result {
        crate::findings::record(tx, result, approved.private).await?;
    }
    Ok(Attempt {
        attempt_id,
        registration_id: registration,
        input_id: input.map(|input| input.id.clone()),
        input_revision: revision,
        job_id,
        evaluated: result.is_some(),
    })
}

/// Preserve the original approval, evidence references and exact evaluation method.
pub(super) fn result(
    id: &str,
    selection: &Selection,
    binding: &Binding,
    evaluation: Decision,
) -> Result<CheckResult, CheckError> {
    Ok(CheckResult {
        check_id: id.to_owned(),
        check: selection.check.clone(),
        check_name: binding.check_name.clone(),
        subject: selection.subject.clone(),
        through: position(selection.through)?,
        checked_at: jiff::Timestamp::now().to_string(),
        input: selection.input.clone(),
        method: evaluation.method,
        method_version: METHOD_VERSION,
        outcome: evaluation.outcome,
        requirements: evaluation.requirements,
        state_scope_invalid: evaluation.state_scope_invalid,
        gaps: evaluation.gaps,
        uncertainty: None,
    })
}
