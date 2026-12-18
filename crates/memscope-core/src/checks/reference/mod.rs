//! Independent reference ownership and immutable subject binding revisions.

pub(super) mod planned;

use memscope_protocol::check::{
    ApprovedReference, BoundReference, CheckInputDataRef, CheckInputRef, CheckRef,
    ReferenceProvenance, ReferenceSource,
};
use memscope_protocol::evidence::EventRef;
use serde::Serialize;
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection};
use uuid::Uuid;

use super::access::CheckActor;
use super::administration::{Binding, CheckAdministration, CheckError, binding, valid_text};

/// Limit the complete admitted reference without silently dropping any slots.
const MAX_REFERENCE_BYTES: usize = 32 * 1024;
/// Cap per-check reference positions and bound the UI's on-demand choices.
const MAX_REFERENCE_SLOTS: usize = 64;

impl CheckAdministration {
    /// Freeze independent reference data for a private check before its subjects exist.
    ///
    /// The owner later selects and confirms applicability through the regular
    /// check workflow. No observation or check is created by this operation.
    ///
    /// # Errors
    /// Rejects inactive or public checks and unsupported reference material.
    pub async fn freeze_reference(
        &self,
        check: &CheckRef,
        texts: Vec<String>,
        source: ReferenceSource,
    ) -> Result<CheckInputDataRef, CheckError> {
        let mut tx = self.pool.begin().await?;
        let approved = binding(&mut tx, &self.actor, check, true).await?;
        if !approved.private {
            return Err(CheckError::Forbidden);
        }
        let reference = approve(&mut tx, &self.actor, check, &approved, texts, source).await?;
        tx.commit().await?;
        Ok(reference.data)
    }

    /// Freeze independently reviewed source text for a shareable comparison.
    /// Only an active public check and an explicitly approved external excerpt
    /// qualify. Ordinary check inputs and held imports have no such grant.
    /// # Errors
    /// Rejects an inactive or private check, unsuitable provenance, or invalid text.
    pub async fn freeze_comparison_reference(
        &self,
        check: &CheckRef,
        texts: Vec<String>,
        source: ReferenceSource,
    ) -> Result<CheckInputDataRef, CheckError> {
        let mut tx = self.pool.begin().await?;
        let approved = binding(&mut tx, &self.actor, check, true).await?;
        if approved.private || !matches!(source, ReferenceSource::Excerpt { .. }) {
            return Err(CheckError::Forbidden);
        }
        let reference = approve(&mut tx, &self.actor, check, &approved, texts, source).await?;
        sqlx::query(
            "UPDATE check_input_data SET approved_for_comparison = true WHERE data_id = $1",
        )
        .bind(&reference.data.id)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(reference.data)
    }
}

/// Current independent binding, including the retained approved text.
#[derive(FromRow)]
struct InputRow {
    /// Stable identity of the selected subject input.
    input_id: String,
    /// A correction gets a new immutable input revision.
    revision: i64,
    /// The exact approved independent data.
    data_id: String,
}

/// Stored independent reference and its owned content object.
#[derive(FromRow)]
struct ReferenceRow {
    /// Immutable approved data identity.
    data_id: String,
    /// Complete retained array, verified against its content manifest.
    bytes: Vec<u8>,
    /// Public summary matching the authority of the original source.
    provenance: Json<ReferenceProvenance>,
}

impl ReferenceRow {
    /// Project an authorized owner and its complete text.
    fn into_reference(self) -> Result<ApprovedReference, CheckError> {
        Ok(ApprovedReference {
            data: CheckInputDataRef {
                id: self.data_id,
                revision: "1".to_owned(),
            },
            texts: serde_json::from_slice(&self.bytes)?,
            source: self.provenance.0,
        })
    }
}

/// Resolve the one current input for this exact approved check and subject.
pub(super) async fn current(
    tx: &mut PgConnection,
    check: &CheckRef,
    subject: &EventRef,
) -> Result<Option<BoundReference>, CheckError> {
    let row = sqlx::query_as::<_, InputRow>(
        "SELECT input_id, revision, data_id FROM check_inputs
         WHERE approval_id = $1 AND source_id = $2 AND event_id = $3
         ORDER BY revision DESC LIMIT 1",
    )
    .bind(&check.id)
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .fetch_optional(&mut *tx)
    .await?;
    let Some(row) = row else { return Ok(None) };
    let reference = approved(
        tx,
        check,
        &CheckInputDataRef {
            id: row.data_id,
            revision: "1".to_owned(),
        },
        true,
    )
    .await?;
    Ok(Some(BoundReference {
        input: CheckInputRef {
            id: row.input_id,
            revision: row.revision.to_string(),
        },
        reference,
    }))
}

/// Load the exact immutable input fixed for an evaluation attempt.
pub(super) async fn bound(
    tx: &mut PgConnection,
    check: &CheckRef,
    subject: &EventRef,
    input: &CheckInputRef,
) -> Result<ApprovedReference, CheckError> {
    let data_id: String = sqlx::query_scalar(
        "SELECT data_id FROM check_inputs
         WHERE approval_id = $1 AND input_id = $2 AND revision::text = $3
           AND source_id = $4 AND event_id = $5",
    )
    .bind(&check.id)
    .bind(&input.id)
    .bind(&input.revision)
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(CheckError::NotFound)?;
    approved(
        tx,
        check,
        &CheckInputDataRef {
            id: data_id,
            revision: "1".to_owned(),
        },
        true,
    )
    .await
}

/// Keep scope matching and content verification identical for all reference reads.
pub(crate) async fn approved(
    tx: &mut PgConnection,
    check: &CheckRef,
    data: &CheckInputDataRef,
    allow_planned: bool,
) -> Result<ApprovedReference, CheckError> {
    if data.revision != "1" {
        return Err(CheckError::NotFound);
    }
    let row = sqlx::query_as::<_, ReferenceRow>(
        "SELECT d.data_id, body.bytes, d.provenance FROM check_input_data d
         JOIN content_objects o ON o.content_id = d.text_content AND o.source_complete AND o.verified
         JOIN LATERAL (
             SELECT string_agg(c.bytes, ''::bytea ORDER BY chunk_index) AS bytes
             FROM content_chunks c WHERE c.content_id = o.content_id
         ) body ON octet_length(body.bytes) = o.byte_length
            AND encode(sha256(body.bytes), 'hex') = o.sha256
         WHERE d.approval_id = $1 AND d.data_id = $2 AND (d.planned_slot IS NULL OR $3)",
    ).bind(&check.id).bind(&data.id).bind(allow_planned).fetch_optional(tx).await?.ok_or(CheckError::NotFound)?;
    row.into_reference()
}

/// Find bounded reuse options within the same independently approved check.
pub(super) async fn reusable(
    tx: &mut PgConnection,
    check: &CheckRef,
) -> Result<Vec<ApprovedReference>, CheckError> {
    let ids: Vec<String> = sqlx::query_scalar(
        "SELECT data_id FROM check_input_data WHERE approval_id = $1 AND planned_slot IS NULL
         ORDER BY approved_at DESC, data_id DESC LIMIT 8",
    )
    .bind(&check.id)
    .fetch_all(&mut *tx)
    .await?;
    let mut visible = Vec::with_capacity(ids.len());
    for id in ids {
        match approved(
            tx,
            check,
            &CheckInputDataRef {
                id,
                revision: "1".to_owned(),
            },
            false,
        )
        .await
        {
            Ok(reference) => visible.push(reference),
            Err(CheckError::NotFound) => {}
            Err(error) => return Err(error),
        }
    }
    Ok(visible)
}

/// Freeze independently supplied text and verified source during approval.
pub(super) async fn approve(
    tx: &mut PgConnection,
    actor: &CheckActor,
    check: &CheckRef,
    binding: &Binding,
    texts: Vec<String>,
    source: ReferenceSource,
) -> Result<ApprovedReference, CheckError> {
    if binding.superseded_through.is_some() {
        return Err(CheckError::Conflict);
    }
    let bytes = reference_bytes(binding, &texts)?;
    let (provenance, original, source_owner) = match source {
        ReferenceSource::Attestation { note } => {
            if !binding.attestation_allowed {
                return Err(CheckError::StrongerReferenceRequired);
            }
            if note.as_ref().is_some_and(|note| !valid_text(note, 1024)) {
                return Err(CheckError::Invalid);
            }
            (ReferenceProvenance::Attestation { note }, None, None)
        }
        ReferenceSource::ExistingContent { owner, slot } => {
            let old = approved(tx, check, &owner, false).await?;
            if old.texts.get(slot).is_none() {
                return Err(CheckError::NotFound);
            }
            if !binding.attestation_allowed
                && matches!(old.source, ReferenceProvenance::Attestation { .. })
            {
                return Err(CheckError::StrongerReferenceRequired);
            }
            let identity = owner.id.clone();
            (
                ReferenceProvenance::ExistingContent { owner, slot },
                None,
                Some(identity),
            )
        }
        ReferenceSource::Excerpt { origin, excerpt } => {
            if !valid_text(&origin, 1024) || !valid_text(&excerpt, MAX_REFERENCE_BYTES) {
                return Err(CheckError::Invalid);
            }
            let original = (texts.as_slice() != [excerpt.as_str()]).then_some(excerpt);
            (ReferenceProvenance::Excerpt { origin }, original, None)
        }
    };
    let data = insert(
        tx,
        actor,
        check,
        &bytes,
        &provenance,
        original.as_deref(),
        source_owner.as_deref(),
    )
    .await?;
    Ok(ApprovedReference {
        data,
        texts,
        source: provenance,
    })
}

/// Validate complete ordered reference bytes before any content write.
pub(super) fn reference_bytes(binding: &Binding, texts: &[String]) -> Result<Vec<u8>, CheckError> {
    if !binding.profile.requires_reference()
        || texts.len() > MAX_REFERENCE_SLOTS
        || texts
            .iter()
            .any(|text| !valid_text(text, MAX_REFERENCE_BYTES))
        || (texts.is_empty() && !binding.empty_reference_allowed)
    {
        return Err(CheckError::Invalid);
    }
    let bytes = serde_json::to_vec(texts)?;
    if bytes.len() > MAX_REFERENCE_BYTES {
        return Err(CheckError::Invalid);
    }
    Ok(bytes)
}

/// Store one independently approved content owner, using the Journal's chunk storage.
pub(super) async fn insert<P: Serialize + Sync>(
    tx: &mut PgConnection,
    actor: &CheckActor,
    check: &CheckRef,
    bytes: &[u8],
    provenance: &P,
    original: Option<&str>,
    source_owner: Option<&str>,
) -> Result<CheckInputDataRef, CheckError> {
    let body = store_content(tx, bytes).await?;
    let original_id = match original {
        Some(original) => Some(store_content(tx, original.as_bytes()).await?),
        None => None,
    };
    let id = Uuid::new_v4().to_string();
    sqlx::query(
        "INSERT INTO check_input_data
            (data_id, approval_id, text_content, source_content, provenance, original_data_id, approver)
         VALUES ($1, $2, $3, $4, $5, $6, $7)",
    )
    .bind(&id)
    .bind(&check.id)
    .bind(body)
    .bind(original_id)
    .bind(Json(serde_json::to_value(provenance)?))
    .bind(source_owner)
    .bind(&actor.principal)
    .execute(tx)
    .await?;
    Ok(CheckInputDataRef {
        id,
        revision: "1".to_owned(),
    })
}

/// Attach the complete authorized bytes and their manifest inside the owner transaction.
async fn store_content(tx: &mut PgConnection, bytes: &[u8]) -> Result<i64, CheckError> {
    const CHUNK_BYTES: usize = 8192;
    let size = i64::try_from(bytes.len()).map_err(|_| CheckError::Invalid)?;
    let chunks =
        i64::try_from(bytes.len().div_ceil(CHUNK_BYTES)).map_err(|_| CheckError::Invalid)?;
    let id = sqlx::query_scalar(
        "INSERT INTO content_objects
            (byte_length, chunk_count, sha256, source_complete, received_chunks, received_bytes, verified)
         VALUES ($1, $2, encode(sha256($3), 'hex'), true, $2, $1, true) RETURNING content_id",
    ).bind(size).bind(chunks).bind(bytes).fetch_one(&mut *tx).await?;
    for (index, part) in bytes.chunks(CHUNK_BYTES).enumerate() {
        sqlx::query("INSERT INTO content_chunks VALUES ($1, $2, $3)")
            .bind(id)
            .bind(i64::try_from(index).map_err(|_| CheckError::Invalid)?)
            .bind(part)
            .execute(&mut *tx)
            .await?;
    }
    Ok(id)
}

/// Bind a frozen data revision to the actual subject. A correction appends history.
pub(super) async fn bind(
    tx: &mut PgConnection,
    actor: &CheckActor,
    check: &CheckRef,
    subject: &EventRef,
    existing: Option<&CheckInputRef>,
    data: &CheckInputDataRef,
    task_start: Option<&str>,
) -> Result<CheckInputRef, CheckError> {
    let (id, revision) = match existing {
        Some(input) => (
            &input.id,
            input
                .revision
                .parse::<i64>()
                .ok()
                .and_then(|r| r.checked_add(1))
                .ok_or(CheckError::Invalid)?,
        ),
        None => (&Uuid::new_v4().to_string(), 1),
    };
    sqlx::query(
        "INSERT INTO check_inputs
            (input_id, revision, approval_id, source_id, event_id, data_id, confirmed_by, applicability)
         SELECT $1, $2, $3, source_id, event_id, $6, $7,
             jsonb_strip_nulls(jsonb_build_object(
                 'position', position::text, 'run_id', run_id, 'session_id', session_id,
                 'task_start_event_id', $8::text))
         FROM journal_events WHERE source_id = $4 AND event_id = $5",
    )
    .bind(id)
    .bind(revision)
    .bind(&check.id)
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(&data.id)
    .bind(&actor.principal)
    .bind(task_start)
    .execute(tx)
    .await?;
    Ok(CheckInputRef {
        id: id.clone(),
        revision: revision.to_string(),
    })
}
