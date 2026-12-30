//! Read-only preparation and atomic registration of authorized checks.

use memscope_protocol::check::{
    CheckApproval, CheckPreparation, CheckRegistration, PrepareCheck, ReferenceInput, RunCheck,
};
use sqlx::{FromRow, PgPool};

use crate::Journal;
use crate::checks::access::CheckActor;
use crate::checks::administration::{Binding, CheckAdministration, CheckError};
use crate::checks::administration::{binding, committed, subject};
use crate::checks::qualification::{QualifiedCheck, SubjectEvidence};
use crate::checks::{reference, submission};

/// Active revision and its fixed metadata from a single scoped read.
#[derive(FromRow)]
struct Approval {
    /// Identity assigned to this approval.
    approval_id: String,
    /// Exact immutable revision.
    revision: i64,
    /// Registered settings and authority.
    #[sqlx(flatten)]
    binding: Binding,
}

impl Journal {
    /// List only visible active approvals for the local Target. Reading the
    /// checks does not register or execute a check.
    ///
    /// # Errors
    /// Denies unusable credentials and reports storage failure.
    pub async fn check_approvals(&self, token: &str) -> Result<Vec<CheckApproval>, CheckError> {
        self.workbench_actor(token)?;
        let rows = sqlx::query_as::<_, Approval>(
            "SELECT * FROM check_bindings WHERE NOT private AND revoked_at IS NULL
               AND superseded_through IS NULL ORDER BY check_name, approval_id LIMIT 64",
        )
        .fetch_all(&self.pool)
        .await?;
        rows.into_iter()
            .map(|approval| {
                approval.binding.verify_definition()?;
                Ok(summary(
                    &approval.binding,
                    memscope_protocol::check::CheckRef {
                        id: approval.approval_id,
                        revision: approval.revision.to_string(),
                    },
                ))
            })
            .collect()
    }

    /// Read whether a check applies to the subject and what evidence it can use.
    ///
    /// # Errors
    /// Rejects unknown or out-of-scope bindings and unauthenticated callers.
    pub async fn prepare_check(
        &self,
        token: &str,
        request: PrepareCheck,
    ) -> Result<CheckPreparation, CheckError> {
        let actor = self.workbench_actor(token)?;
        prepare(&self.pool, &actor, request, self.allow_write_review).await
    }

    /// Register a local operator's check with optional independent reference approval.
    ///
    /// # Errors
    /// Rejects invalid authority, source, input, or optimistic preconditions.
    pub async fn run_check(
        &self,
        token: &str,
        request: RunCheck,
    ) -> Result<CheckRegistration, CheckError> {
        let actor = self.workbench_actor(token)?;
        run(&self.pool, &actor, request).await
    }
}

impl CheckAdministration {
    /// Prepare through the same Core operation using the Journal owner identity.
    ///
    /// # Errors
    /// Rejects unknown or out-of-scope check revisions and observations.
    pub async fn prepare(&self, request: PrepareCheck) -> Result<CheckPreparation, CheckError> {
        prepare(&self.pool, &self.actor, request, false).await
    }

    /// Submit through the same atomic operation used by Workbench.
    ///
    /// # Errors
    /// Rejects stale preconditions, incorrect scope and invalid reference data.
    pub async fn run(&self, request: RunCheck) -> Result<CheckRegistration, CheckError> {
        run(&self.pool, &self.actor, request).await
    }
}

/// Use a read-only snapshot for a consistent, side-effect-free preparation.
async fn prepare(
    pool: &PgPool,
    actor: &CheckActor,
    request: PrepareCheck,
    allow_write_review: bool,
) -> Result<CheckPreparation, CheckError> {
    let mut tx = pool.begin().await?;
    sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        .execute(&mut *tx)
        .await?;
    let approved = binding(&mut tx, actor, &request.check, false).await?;
    if let Some(job_id) = &request.job_id {
        let (registration, preview, current) =
            crate::checks::review::preview_job(&mut tx, &request, &approved, job_id).await?;
        let (preview, review) = if allow_write_review
            && approved.superseded_through.is_none()
            && registration.status == memscope_protocol::check::CheckStatus::Pending
            && approved.profile.preset == memscope_protocol::check::CheckPreset::SourceFidelity
        {
            crate::checks::review::workbench::prepare(&mut tx, actor, job_id).await?
        } else {
            (preview, None)
        };
        tx.commit().await?;
        return Ok(CheckPreparation {
            check: summary(&approved, request.check),
            subject: request.subject,
            current,
            reusable: Vec::new(),
            can_run: false,
            attestation_allowed: false,
            empty_reference_allowed: false,
            gaps: preview.gaps.clone(),
            preview,
            registration: Some(registration),
            review,
        });
    }
    let through = committed(&mut tx).await?;
    let registration = super::latest(&mut tx, &request.check, &request.subject).await?;
    let can_run = approved.superseded_through.is_none();
    let review_job = registration
        .as_ref()
        .filter(|receipt| receipt.status == memscope_protocol::check::CheckStatus::Pending)
        .and_then(|receipt| receipt.job_id.as_deref())
        .filter(|_| {
            allow_write_review
                && can_run
                && approved.profile.preset == memscope_protocol::check::CheckPreset::SourceFidelity
        });
    let observation = subject(&mut tx, &approved, &request.subject, through, None).await?;
    let current = reference::current(&mut tx, &request.check, &request.subject).await?;
    let evidence = SubjectEvidence {
        subject: &request.subject,
        through,
        basis_position: None,
        observation: &observation,
        input: current.as_ref().map(|value| &value.input),
        data: current.as_ref().map(|value| &value.reference),
    };
    let (preview, review) = if let Some(job_id) = review_job {
        crate::checks::review::workbench::prepare(&mut tx, actor, job_id).await?
    } else {
        (
            QualifiedCheck::resolve(
                &mut tx,
                approved.profile,
                &approved.registered_question,
                evidence,
                None,
            )
            .await?
            .preview()?,
            None,
        )
    };
    let reusable = if can_run && approved.profile.requires_reference() {
        reference::reusable(&mut tx, &request.check).await?
    } else {
        Vec::new()
    };
    tx.commit().await?;
    Ok(CheckPreparation {
        check: summary(&approved, request.check),
        subject: request.subject,
        current,
        reusable,
        can_run,
        attestation_allowed: approved.attestation_allowed,
        empty_reference_allowed: approved.empty_reference_allowed,
        gaps: preview.gaps.clone(),
        preview,
        registration,
        review,
    })
}

/// Bind the actual authorization, event and reference before any evaluation.
/// Normalized requests retain one registration across exact retries.
async fn run(
    pool: &PgPool,
    actor: &CheckActor,
    request: RunCheck,
) -> Result<CheckRegistration, CheckError> {
    let fingerprint = submission::fingerprint(&request)?;
    let mut tx = pool.begin().await?;
    submission::lock_submission(&mut tx, actor, request.request_id).await?;
    let through = committed(&mut tx).await?;
    let approved = binding(&mut tx, actor, &request.check, true).await?;
    let observation = subject(&mut tx, &approved, &request.subject, through, None).await?;
    if let Some(existing) =
        super::submission(&mut tx, actor, request.request_id, &fingerprint).await?
    {
        return Ok(existing);
    }
    if approved.superseded_through.is_some() {
        return Err(CheckError::Conflict);
    }
    let current = reference::current(&mut tx, &request.check, &request.subject).await?;
    let current_input = current.as_ref().map(|value| &value.input);
    if current_input != request.expected_input.as_ref() {
        return Err(CheckError::Conflict);
    }
    let (input, data) = if let Some(proposed) = request.reference {
        if !approved.profile.requires_reference()
            || !request.confirm_applicability
            || request.replace_existing != current_input.is_some()
        {
            return Err(CheckError::Invalid);
        }
        let (reference, start) = match proposed {
            ReferenceInput::New { texts, source } => (
                reference::approve(&mut tx, actor, &request.check, &approved, texts, source)
                    .await?,
                None,
            ),
            ReferenceInput::Reuse { data } => {
                let start = reference::planned::matching_start(
                    &mut tx,
                    actor,
                    &request.check,
                    &request.subject,
                    through,
                    &data,
                )
                .await?;
                (
                    reference::approved(&mut tx, &request.check, &data, start.is_some()).await?,
                    start,
                )
            }
        };
        let input = reference::bind(
            &mut tx,
            actor,
            &request.check,
            &request.subject,
            current_input,
            &reference.data,
            start.as_deref(),
        )
        .await?;
        (Some(input), Some(reference))
    } else {
        if request.confirm_applicability || request.replace_existing {
            return Err(CheckError::Invalid);
        }
        current.map_or((None, None), |value| {
            (Some(value.input), Some(value.reference))
        })
    };
    let selection = super::Selection {
        check: request.check,
        subject: request.subject,
        through,
        basis_position: None,
        input,
    };
    let registration = super::register(
        &mut tx,
        actor,
        &selection,
        &approved,
        &observation,
        data.as_ref(),
    )
    .await?;
    super::record_submission(
        &mut tx,
        actor,
        request.request_id,
        &fingerprint,
        &registration,
    )
    .await?;
    tx.commit().await?;
    Ok(registration.receipt())
}

/// Show the approval with its actual subject kind and independent input obligation.
fn summary(binding: &Binding, check: memscope_protocol::check::CheckRef) -> CheckApproval {
    CheckApproval {
        check,
        name: binding.check_name.clone(),
        source_id: binding.source_id.clone(),
        subject_kind: binding.subject_kind.clone(),
        mode: binding.mode(),
        requires_reference: binding.profile.requires_reference(),
    }
}
