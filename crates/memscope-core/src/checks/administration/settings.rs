//! Approve user-defined check settings over supported evidence profiles.

use memscope_protocol::check::{
    ApproveRegisteredCheck, BindingSource, CheckMode, CheckPreset, CheckPreview, CheckRef,
    CheckTemplate,
};
use memscope_protocol::evidence::EventRef;
use sqlx::{PgPool, types::Json};
use uuid::Uuid;

use super::Profile;
use super::{CheckAdministration, CheckError, committed, cursor, revoke};
use crate::Journal;
use crate::checks::access::CheckActor;
use crate::checks::qualification::{QualifiedCheck, SubjectEvidence};
use crate::checks::submission::{fingerprint, lock_submission};

impl Journal {
    /// List supported starting points for authoring a registered check.
    ///
    /// # Errors
    /// Requires a valid Workbench operator session.
    pub fn check_templates(&self, token: &str) -> Result<Vec<CheckTemplate>, CheckError> {
        self.workbench_actor(token)?;
        Ok([
            CheckPreset::SourceFidelity,
            CheckPreset::TaskCompletion,
            CheckPreset::TaskBehavior,
            CheckPreset::EffectiveState,
            CheckPreset::StateTransition,
        ]
        .into_iter()
        .map(Profile::from)
        .filter(|profile| {
            profile.supported(
                self.sources.backend_profile.as_ref(),
                self.sources.complete_context_mapping,
            )
        })
        .filter(|profile| {
            profile.preset != CheckPreset::StateTransition
                || (self.sources.native_write_scope.is_some()
                    && self
                        .sources
                        .execution_authentication
                        .as_ref()
                        .is_some_and(|authority| authority.trusted_change_subject.is_some()))
        })
        .map(Profile::template)
        .collect())
    }

    /// List only source identities and roles registered for the local Target.
    ///
    /// # Errors
    /// Denies invalid credentials and reports Journal storage errors.
    pub async fn check_sources(&self, token: &str) -> Result<Vec<BindingSource>, CheckError> {
        self.workbench_actor(token)?;
        let sources = sqlx::query_as::<_, (String, String)>(
            "SELECT source_id, kind FROM journal_sources WHERE kind IN ('backend', 'execution')
             ORDER BY kind, source_id",
        )
        .fetch_all(&self.pool)
        .await?;
        Ok(sources
            .into_iter()
            .map(|(id, kind)| BindingSource { id, kind })
            .collect())
    }

    /// Preview an authorized example before activation, including for a future trigger.
    ///
    /// # Errors
    /// Rejects unsupported settings, held checks and observations outside the proposed scope.
    pub async fn preview_check(
        &self,
        token: &str,
        request: &ApproveRegisteredCheck,
        subject: &EventRef,
    ) -> Result<CheckPreview, CheckError> {
        let actor = self.workbench_actor(token)?;
        let profile = Profile::validate(request, actor.owner)?;
        if request.source_id != subject.source_id {
            return Err(CheckError::NotFound);
        }
        let mut tx = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        profile.verify_source(&mut tx, &request.source_id).await?;
        let through = committed(&mut tx).await?;
        let Json(observation) = sqlx::query_scalar(
            "SELECT observation FROM journal_events WHERE source_id = $1 AND event_id = $2
               AND observation #>> '{payload,kind}' = $3 AND position <= $4",
        )
        .bind(&subject.source_id)
        .bind(&subject.event_id)
        .bind(profile.subject_kind)
        .bind(through)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(CheckError::NotFound)?;
        let evidence = SubjectEvidence {
            subject,
            through,
            basis_position: None,
            observation: &observation,
            input: None,
            data: None,
        };
        let qualified =
            QualifiedCheck::resolve(&mut tx, profile, &request.question, evidence, None).await?;
        let preview = qualified.preview()?;
        tx.commit().await?;
        Ok(preview)
    }

    /// Revoke one public approval at the current Journal position.
    ///
    /// # Errors
    /// Denies invalid credentials, held approvals and unavailable revisions.
    pub async fn revoke_public_check(
        &self,
        token: &str,
        check: &CheckRef,
    ) -> Result<(), CheckError> {
        let actor = self.workbench_actor(token)?;
        let mut tx = self.pool.begin().await?;
        revoke(&mut tx, &actor, check).await?;
        tx.commit().await?;
        Ok(())
    }

    /// Approve public check settings through the local Workbench operator session.
    ///
    /// # Errors
    /// Rejects unavailable sources, stale approval revisions and requests outside
    /// the local Workbench operator's authority.
    pub async fn approve_registered_check(
        &self,
        token: &str,
        request: ApproveRegisteredCheck,
    ) -> Result<CheckRef, CheckError> {
        let actor = self.workbench_actor(token)?;
        approve(&self.pool, &actor, request).await
    }
}

impl CheckAdministration {
    /// Approve public or owner-held check settings on an initialized Journal.
    ///
    /// # Errors
    /// Rejects invalid settings, stale approval revisions and unqualified sources.
    pub async fn approve_registered_check(
        &self,
        request: ApproveRegisteredCheck,
    ) -> Result<CheckRef, CheckError> {
        approve(&self.pool, &self.actor, request).await
    }
}

async fn approve(
    pool: &PgPool,
    actor: &CheckActor,
    mut request: ApproveRegisteredCheck,
) -> Result<CheckRef, CheckError> {
    let profile = Profile::validate(&request, actor.owner)?;
    request
        .investigation
        .question
        .get_or_insert_with(|| profile.investigation_goal().to_owned());
    let request_digest = fingerprint(&request)?;
    let definition = profile.digest(
        &request.question,
        request.attestation_allowed,
        request.empty_reference_allowed,
        request.fact_supply_verified,
    )?;
    let mut tx = pool.begin().await?;
    lock_submission(&mut tx, actor, request.request_id).await?;
    if let Some((id, revision, digest)) = sqlx::query_as::<_, (String, i64, Vec<u8>)>(
        "SELECT approval_id, revision, registered_request_digest
         FROM check_bindings WHERE registered_request_id = $1
           AND approved_by = $2 AND revoked_at IS NULL",
    )
    .bind(request.request_id)
    .bind(&actor.principal)
    .fetch_optional(&mut *tx)
    .await?
    {
        if digest != request_digest {
            return Err(CheckError::Conflict);
        }
        return Ok(CheckRef {
            id,
            revision: revision.to_string(),
        });
    }
    profile.verify_source(&mut tx, &request.source_id).await?;
    let through = cursor(&mut tx).await?;
    let revision = if let Some(previous) = &request.replaces {
        let revision: i64 = sqlx::query_scalar(
            "UPDATE check_bindings SET superseded_through = $3
             WHERE approval_id = $1 AND revision::text = $2
               AND private = $4 AND revoked_at IS NULL AND superseded_through IS NULL
             RETURNING revision",
        )
        .bind(&previous.id)
        .bind(&previous.revision)
        .bind(through)
        .bind(request.private)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(CheckError::Conflict)?;
        revision.checked_add(1).ok_or(CheckError::Invalid)?
    } else {
        1
    };
    let id = Uuid::new_v4().to_string();
    let inserted = sqlx::query(
        "INSERT INTO check_bindings
            (approval_id, revision, previous_approval_id, source_id, subject_kind, check_name, definition_digest,
             approval_basis, approved_by, approved_through, continuous_through, private, attestation_allowed,
             empty_reference_allowed, fact_supply_verified, registered_check, registered_question,
             registered_request_id, registered_request_digest, investigation_settings)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17, $18, $19, $20)
         ON CONFLICT (registered_request_id) DO NOTHING",
    )
    .bind(&id)
    .bind(revision)
    .bind(request.replaces.as_ref().map(|reference| &reference.id))
    .bind(&request.source_id)
    .bind(profile.subject_kind)
    .bind(&request.name)
    .bind(definition.as_slice())
    .bind(request.basis.as_deref().unwrap_or(profile.question(&request.question)))
    .bind(&actor.principal)
    .bind(through)
    .bind((request.mode == CheckMode::Continuous).then_some(through))
    .bind(request.private)
    .bind(request.attestation_allowed)
    .bind(request.empty_reference_allowed)
    .bind(request.fact_supply_verified)
    .bind(profile.key)
    .bind(Json(&request.question))
    .bind(request.request_id)
    .bind(request_digest.as_slice())
    .bind(Json(request.investigation))
    .execute(&mut *tx)
    .await?;
    if inserted.rows_affected() != 1 {
        return Err(CheckError::Conflict);
    }
    tx.commit().await?;
    Ok(CheckRef {
        id,
        revision: revision.to_string(),
    })
}
