//! Freeze independent reference data and associate it with a planned or real subject.

use memscope_protocol::{
    ApprovedReference, ImportReference, ImportSource, ImportedReference, LoaderSource,
    ReferenceInput, ReferencePlacement, ReferenceProvenance, RuleInputDataRef, RuleInputRef,
};
use sqlx::PgPool;
use sqlx::types::Json;

use super::access::CheckActor;
use super::administration::{
    RuleAdministration, RuleError, binding, committed, subject, valid_text,
};
use super::{evaluation, reference};
use crate::Journal;

impl Journal {
    /// Approve independent reference material under the current check credential.
    ///
    /// # Errors
    /// Requires reference approval permission and a verified source and scope.
    pub async fn import_reference(
        &self,
        token: &str,
        request: ImportReference,
    ) -> Result<ImportedReference, RuleError> {
        let actor = self.check_actor(token).map_err(|_| RuleError::Forbidden)?;
        commit(&self.pool, &actor, request).await
    }
}

impl RuleAdministration {
    /// Use the same reference contract from the authenticated independent loader.
    ///
    /// # Errors
    /// Rejects invalid provenance, scope, missing authority and stale revisions.
    pub async fn import_reference(
        &self,
        request: ImportReference,
    ) -> Result<ImportedReference, RuleError> {
        commit(&self.pool, &self.actor, request).await
    }
}

/// Atomically freeze the approved data and any verified actual applicability.
async fn commit(
    pool: &PgPool,
    actor: &CheckActor,
    request: ImportReference,
) -> Result<ImportedReference, RuleError> {
    if !actor.can_approve || (matches!(request.source, ImportSource::Loader(_)) && !actor.owner) {
        return Err(RuleError::Forbidden);
    }
    let fingerprint = evaluation::fingerprint(&request)?;
    let mut tx = pool.begin().await?;
    evaluation::lock_submission(&mut tx, actor, request.request_id).await?;
    let through = committed(&mut tx).await?;
    let approved = binding(&mut tx, actor, &request.rule, true).await?;
    if approved.source_id != request.scope {
        return Err(RuleError::NotFound);
    }
    if matches!(&request.source, ImportSource::Loader(_))
        && matches!(request.placement, ReferencePlacement::Subject { .. })
    {
        return Err(RuleError::Unsupported);
    }
    let offered_subject = match &request.placement {
        ReferencePlacement::Planned { slot } if valid_text(slot, 1024) => None,
        ReferencePlacement::Planned { .. } => return Err(RuleError::Invalid),
        ReferencePlacement::Subject { subject: event, .. } => {
            Some(subject(&mut tx, &approved, event, through).await?)
        }
    };
    type Replay = (Vec<u8>, String, Option<Json<RuleInputRef>>);
    let replay: Option<Replay> = sqlx::query_as(
        "SELECT fingerprint, data_id, input FROM reference_submissions WHERE actor = $1 AND request_id = $2",
    ).bind(&actor.principal).bind(request.request_id).fetch_optional(&mut *tx).await?;
    if let Some((digest, id, input)) = replay {
        if digest != fingerprint {
            return Err(RuleError::Conflict);
        }
        return Ok(ImportedReference {
            data: RuleInputDataRef {
                id,
                revision: "1".into(),
            },
            input: input.map(|input| input.0),
        });
    }
    let data = match request.source {
        ImportSource::Human(source) => {
            reference::approve(
                &mut tx,
                actor,
                &request.rule,
                &approved,
                ReferenceInput::New {
                    texts: request.texts,
                    source,
                },
            )
            .await?
        }
        ImportSource::Loader(source) => {
            let LoaderSource::Benchmark {
                dataset_revision,
                file_digest,
                sample_locator,
                annotation_locator,
                cutoff,
                conversion_version,
            } = &source;
            if ![
                dataset_revision,
                sample_locator,
                annotation_locator,
                conversion_version,
            ]
            .into_iter()
            .all(|text| valid_text(text, 1024))
                || file_digest.len() != 64
                || !file_digest
                    .bytes()
                    .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
                || cutoff
                    .original_time
                    .as_ref()
                    .is_some_and(|time| !valid_text(time, 128))
            {
                return Err(RuleError::Invalid);
            }
            let bytes = reference::reference_bytes(&approved, &request.texts)?;
            let provenance = ReferenceProvenance::Benchmark {
                sample_locator: sample_locator.clone(),
            };
            let origin = serde_json::to_string(&(source, &request.placement))?;
            let data = reference::insert(
                &mut tx,
                actor,
                &request.rule,
                &bytes,
                &provenance,
                Some(&origin),
                None,
            )
            .await?;
            ApprovedReference {
                data,
                texts: request.texts,
                source: provenance,
            }
        }
    };
    if let ReferencePlacement::Planned { slot } = &request.placement {
        sqlx::query("UPDATE rule_input_data SET planned_slot = $2 WHERE data_id = $1")
            .bind(&data.data.id)
            .bind(slot)
            .execute(&mut *tx)
            .await?;
    }
    let mut input = None;
    if let ReferencePlacement::Subject {
        subject,
        expected_input,
        confirm_applicability,
        replace_existing,
    } = request.placement
        && let Some(event) = offered_subject
    {
        let current = reference::current(&mut tx, &request.rule, &subject).await?;
        let existing = current.as_ref().map(|value| &value.input);
        if existing != expected_input.as_ref() {
            return Err(RuleError::Conflict);
        }
        if !confirm_applicability || replace_existing != existing.is_some() {
            return Err(RuleError::Invalid);
        }
        input = Some(
            reference::bind(
                &mut tx,
                actor,
                &request.rule,
                &subject,
                existing,
                &data.data,
            )
            .await?,
        );
        if evaluation::latest(&mut tx, &request.rule, &subject)
            .await?
            .is_some()
        {
            evaluation::register(
                &mut tx,
                actor,
                &evaluation::Selection {
                    rule: request.rule,
                    subject,
                    through,
                    input: input.clone(),
                },
                &approved,
                &event,
                Some(&data),
            )
            .await?;
        }
    }
    sqlx::query("INSERT INTO reference_submissions (actor, request_id, fingerprint, data_id, input) VALUES ($1, $2, $3, $4, $5)")
        .bind(&actor.principal).bind(request.request_id).bind(fingerprint.as_slice())
        .bind(&data.data.id).bind(input.as_ref().map(Json)).execute(&mut *tx).await?;
    tx.commit().await?;
    Ok(ImportedReference {
        data: data.data,
        input,
    })
}
