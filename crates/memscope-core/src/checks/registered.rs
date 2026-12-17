//! Approve user-defined check settings over supported evidence profiles.

use memscope_protocol::{
    ApproveRegisteredCheck, CheckMode, CheckPreset, CheckQuestion, CheckTemplate, RuleRef,
};
use sqlx::{PgPool, types::Json};
use uuid::Uuid;

use super::access::CheckActor;
use super::administration::{RuleAdministration, RuleError, cursor, valid_text};
use super::evaluation::{fingerprint, lock_submission};
use super::source_fidelity;
use crate::Journal;

impl Journal {
    /// List supported starting points for authoring a registered check.
    ///
    /// # Errors
    /// Requires a valid Workbench operator session.
    pub fn check_templates(&self, token: &str) -> Result<Vec<CheckTemplate>, RuleError> {
        self.workbench_actor(token)?;
        Ok(vec![CheckTemplate {
            name: "Memory integrity",
            preset: CheckPreset::SourceFidelity,
            statement: source_fidelity::STATEMENT.into(),
            question: CheckQuestion::Preset,
        }])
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
    ) -> Result<RuleRef, RuleError> {
        let actor = self.workbench_actor(token)?;
        approve(&self.pool, &actor, request).await
    }
}

impl RuleAdministration {
    /// Approve public or owner-held check settings on an initialized Journal.
    ///
    /// # Errors
    /// Rejects invalid settings, stale approval revisions and unqualified sources.
    pub async fn approve_registered_check(
        &self,
        request: ApproveRegisteredCheck,
    ) -> Result<RuleRef, RuleError> {
        approve(&self.pool, &self.actor, request).await
    }
}

async fn approve(
    pool: &PgPool,
    actor: &CheckActor,
    request: ApproveRegisteredCheck,
) -> Result<RuleRef, RuleError> {
    if request.private && !actor.owner {
        return Err(RuleError::Forbidden);
    }
    if !valid_text(&request.name, 100)
        || matches!(&request.question, CheckQuestion::Custom { text } if !valid_text(text, 1024))
    {
        return Err(RuleError::Invalid);
    }
    let request_digest = fingerprint(&request)?;
    let profile = match request.preset {
        CheckPreset::SourceFidelity => source_fidelity::NAME,
    };
    let definition = fingerprint(&(request.preset, &request.question))?;
    let mut tx = pool.begin().await?;
    lock_submission(&mut tx, actor, request.request_id).await?;
    if let Some((id, revision, digest)) = sqlx::query_as::<_, (String, i64, Vec<u8>)>(
        "SELECT rule_id, revision, registered_request_digest
         FROM rule_bindings WHERE registered_request_id = $1
           AND approved_by = $2 AND revoked_at IS NULL",
    )
    .bind(request.request_id)
    .bind(&actor.principal)
    .fetch_optional(&mut *tx)
    .await?
    {
        if digest != request_digest {
            return Err(RuleError::Conflict);
        }
        return Ok(RuleRef {
            id,
            revision: revision.to_string(),
        });
    }
    let _ = sqlx::query_scalar::<_, bool>(
        "SELECT true FROM journal_sources WHERE source_id = $1 AND kind = 'backend'
           AND backend_profile -> 'observations' ? 'extract'
           AND backend_profile -> 'observations' ? 'write'",
    )
    .bind(&request.source_id)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(RuleError::Invalid)?;
    let through = cursor(&mut tx).await?;
    let revision = if let Some(previous) = &request.replaces {
        let revision: i64 = sqlx::query_scalar(
            "UPDATE rule_bindings SET superseded_through = $3
             WHERE rule_id = $1 AND revision::text = $2 AND registered_check IS NOT NULL
               AND private = $4 AND revoked_at IS NULL AND superseded_through IS NULL
             RETURNING revision",
        )
        .bind(&previous.id)
        .bind(&previous.revision)
        .bind(through)
        .bind(request.private)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(RuleError::Conflict)?;
        revision.checked_add(1).ok_or(RuleError::Invalid)?
    } else {
        1
    };
    let id = Uuid::new_v4().to_string();
    let inserted = sqlx::query(
        "INSERT INTO rule_bindings
            (rule_id, revision, previous_rule_id, source_id, subject_kind, rule_name, definition_digest,
             approval_basis, approved_by, approved_through, continuous_through, private, attestation_allowed,
             empty_reference_allowed, fact_supply_verified, registered_check, registered_question,
             registered_request_id, registered_request_digest)
         VALUES ($1, $2, $3, $4, 'mutation', $5, $6, 'Approved check settings', $7, $8, $9, $10,
                false, false, false, $11, $12, $13, $14)
         ON CONFLICT (registered_request_id) DO NOTHING",
    )
    .bind(&id)
    .bind(revision)
    .bind(request.replaces.as_ref().map(|reference| &reference.id))
    .bind(&request.source_id)
    .bind(&request.name)
    .bind(definition.as_slice())
    .bind(&actor.principal)
    .bind(through)
    .bind((request.mode == CheckMode::Continuous).then_some(through))
    .bind(request.private)
    .bind(profile)
    .bind(Json(request.question))
    .bind(request.request_id)
    .bind(request_digest.as_slice())
    .execute(&mut *tx)
    .await?;
    if inserted.rows_affected() != 1 {
        return Err(RuleError::Conflict);
    }
    tx.commit().await?;
    Ok(RuleRef {
        id,
        revision: revision.to_string(),
    })
}
