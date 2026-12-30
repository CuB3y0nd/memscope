//! Freeze independent reference data and associate it with a planned or real subject.

use memscope_protocol::check::{
    ApprovedReference, CheckInputDataRef, CheckInputRef, ImportReference, ImportSource,
    ImportedReference, LoaderSource, ReferencePlacement, ReferenceProvenance,
};
use sqlx::PgPool;
use sqlx::types::Json;

use crate::Journal;
use crate::checks::access::CheckActor;
use crate::checks::administration::{
    CheckAdministration, CheckError, binding, committed, cursor, subject, valid_text,
};
use crate::checks::{reference, submission};

impl Journal {
    /// Approve independent reference material as the local Workbench operator.
    ///
    /// # Errors
    /// Denies unauthorized callers and rejects unverified sources and scope.
    pub async fn import_reference(
        &self,
        token: &str,
        request: ImportReference,
    ) -> Result<ImportedReference, CheckError> {
        let actor = self.workbench_actor(token)?;
        commit(&self.pool, &actor, request).await
    }
}

impl CheckAdministration {
    /// Use the same reference contract from the authenticated independent loader.
    ///
    /// # Errors
    /// Rejects invalid provenance, scope, missing authority and stale revisions.
    pub async fn import_reference(
        &self,
        request: ImportReference,
    ) -> Result<ImportedReference, CheckError> {
        commit(&self.pool, &self.actor, request).await
    }
}

/// Atomically freeze the approved data and any verified actual applicability.
async fn commit(
    pool: &PgPool,
    actor: &CheckActor,
    request: ImportReference,
) -> Result<ImportedReference, CheckError> {
    if matches!(request.source, ImportSource::Loader(_)) && !actor.owner {
        return Err(CheckError::Forbidden);
    }
    let fingerprint = submission::fingerprint(&request)?;
    let mut tx = pool.begin().await?;
    submission::lock_submission(&mut tx, actor, request.request_id).await?;
    let through = if matches!(
        request.placement,
        ReferencePlacement::Planned {
            task_input: Some(_),
            ..
        }
    ) {
        cursor(&mut tx).await?
    } else {
        committed(&mut tx).await?
    };
    let approved = binding(&mut tx, actor, &request.check, true).await?;
    if approved.source_id != request.scope {
        return Err(CheckError::NotFound);
    }
    if matches!(&request.source, ImportSource::Loader(_))
        && matches!(request.placement, ReferencePlacement::Subject { .. })
    {
        return Err(CheckError::Unsupported);
    }
    let offered_subject = match &request.placement {
        ReferencePlacement::Planned { slot, task_input } => {
            if !valid_text(slot, 1024)
                || (task_input.is_some()
                    && (!matches!(&request.source, ImportSource::Loader(_))
                        || !approved.private
                        || !matches!(
                            approved.subject_kind.as_str(),
                            "task_result" | "context_use"
                        )))
            {
                return Err(CheckError::Invalid);
            }
            None
        }
        ReferencePlacement::Subject { subject: event, .. } => {
            Some(subject(&mut tx, &approved, event, through, None).await?)
        }
    };
    type Replay = (Vec<u8>, String, Option<Json<CheckInputRef>>);
    let replay: Option<Replay> = sqlx::query_as(
        "SELECT fingerprint, data_id, input FROM reference_submissions WHERE actor = $1 AND request_id = $2",
    ).bind(&actor.principal).bind(request.request_id).fetch_optional(&mut *tx).await?;
    if let Some((digest, id, input)) = replay {
        if digest != fingerprint {
            return Err(CheckError::Conflict);
        }
        return Ok(ImportedReference {
            data: CheckInputDataRef {
                id,
                revision: "1".into(),
            },
            input: input.map(|input| input.0),
        });
    }
    if approved.superseded_through.is_some() {
        return Err(CheckError::Conflict);
    }
    let data = match request.source {
        ImportSource::Human(source) => {
            reference::approve(
                &mut tx,
                actor,
                &request.check,
                &approved,
                request.texts,
                source,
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
                return Err(CheckError::Invalid);
            }
            let bytes = reference::reference_bytes(&approved, &request.texts)?;
            let provenance = ReferenceProvenance::Benchmark {
                sample_locator: sample_locator.clone(),
            };
            let origin = serde_json::to_string(&source)?;
            let data = reference::insert(
                &mut tx,
                actor,
                &request.check,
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
    if let ReferencePlacement::Planned { slot, task_input } = &request.placement {
        let digest = task_input
            .as_ref()
            .map(|task| reference::planned::input_digest(&task.session_id, &task.input))
            .transpose()?;
        sqlx::query(
            "UPDATE check_input_data SET planned_slot = $2, task_input_digest = $3,
             planned_through = $4 WHERE data_id = $1",
        )
        .bind(&data.data.id)
        .bind(slot)
        .bind(digest.as_ref().map(<[u8; 32]>::as_slice))
        .bind(digest.map(|_| through))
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
        let current = reference::current(&mut tx, &request.check, &subject).await?;
        let existing = current.as_ref().map(|value| &value.input);
        if existing != expected_input.as_ref() {
            return Err(CheckError::Conflict);
        }
        if !confirm_applicability || replace_existing != existing.is_some() {
            return Err(CheckError::Invalid);
        }
        input = Some(
            reference::bind(
                &mut tx,
                actor,
                &request.check,
                &subject,
                existing,
                &data.data,
                None,
            )
            .await?,
        );
        if super::latest(&mut tx, &request.check, &subject)
            .await?
            .is_some()
        {
            super::register(
                &mut tx,
                actor,
                &super::Selection {
                    check: request.check,
                    subject,
                    through,
                    basis_position: None,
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
