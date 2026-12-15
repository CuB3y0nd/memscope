//! Authorized admission and atomic persistence of observation batches.

mod validation;

use memscope_protocol::SnapshotBasis;
use memscope_protocol::{CaptureGap, EventBatch, Observation, ObservationEvent};
use serde::Serialize;
use sqlx::postgres::PgPool;
use sqlx::{PgConnection, types::Json};

use self::validation::valid;
use super::{coverage, sources::SourceKind};
use crate::evidence::content;
use crate::{Error, Journal};

/// A committed position for an observation in an accepted batch.
#[derive(Serialize)]
pub struct Receipt {
    /// The submitted source-local event UUID.
    pub event_id: String,
    /// Journal position encoded as a decimal string.
    pub position: String,
}

impl Journal {
    /// Appends an observation batch under the matching registered ingest grant.
    ///
    /// The source role controls which observations the grant can submit. The
    /// Journal checks optional native write and task authentication evidence
    /// against that registration. It commits admitted observations, coverage
    /// reports and content ownership together. Identical retries return the
    /// original positions. Report-only and content-chunk batches return no receipts.
    ///
    /// # Errors
    /// Returns [`Error::Unauthorized`] when the token or evidence exceeds its
    /// grant, [`Error::InvalidBatch`] for invalid shapes or sizes, and
    /// [`Error::Conflict`] for contradictory evidence. A failed append leaves no
    /// partial commit. Storage errors are reported separately.
    pub async fn append(&self, token: &str, batch: EventBatch) -> Result<Vec<Receipt>, Error> {
        let (kind, source_id) = self.sources.ingest(token)?;
        if matches!(kind, SourceKind::Execution)
            && self
                .sources
                .sdk
                .as_ref()
                .is_some_and(|sdk| !sdk.allows_execution(&batch))
        {
            return Err(Error::Unauthorized);
        }
        if batch.events.iter().any(|event| {
            !kind.allows(&event.payload)
                || !self.sources.allows_write_scope(&event.payload)
                || !self.sources.allows_authentication(event)
        }) {
            return Err(Error::Unauthorized);
        }
        if batch.schema_version != 1
            || batch.events.len() > 32
            || batch.contents.len() > 32
            || batch.gaps.len() > usize::from(coverage::MAX_GAPS)
            || (batch.events.is_empty() && batch.contents.is_empty() && batch.gaps.is_empty())
            || (batch.events.is_empty() && !batch.contents.is_empty() && !batch.gaps.is_empty())
            || batch
                .gaps
                .iter()
                .any(|report| !coverage::valid_report(report))
            || batch.events.iter().any(|event| !valid(event))
        {
            return Err(Error::InvalidBatch);
        }
        if batch.events.is_empty() && !batch.contents.is_empty() {
            content::append_chunks(&self.pool, source_id, batch.contents).await?;
            return Ok(Vec::new());
        }
        let manifests = content::validate_manifests(&batch.events, batch.contents)?;
        append_observations(&self.pool, source_id, batch.events, batch.gaps, &manifests).await
    }
}

/// Commit authorized observations and index their versions in one transaction.
///
/// The caller must establish an ingest grant or administrative database access
/// before passing observations here. The transaction checks snapshot boundaries,
/// records content ownership, and preserves receipts across identical retries.
pub(crate) async fn append_observations(
    pool: &PgPool,
    source_id: &str,
    observations: Vec<Observation>,
    gaps: Vec<CaptureGap>,
    manifests: &content::EventManifests,
) -> Result<Vec<Receipt>, Error> {
    let events = observations
        .into_iter()
        .map(|event| {
            let value = serde_json::to_value(&event)?;
            Ok((event, value))
        })
        .collect::<Result<Vec<_>, Error>>()?;
    let app_contact = events.iter().any(|(event, _)| {
        event.producer_id.is_some()
            && event.producer_epoch.is_some()
            && !matches!(event.payload, ObservationEvent::StateObserved { .. })
    });
    let mut transaction = pool.begin().await?;
    // Serialize cursor allocation with the conflict checks so a later batch
    // cannot commit an observation in a range another batch just reported lost.
    let mut position: i64 = sqlx::query_scalar("SELECT position FROM journal_cursor FOR UPDATE")
        .fetch_one(&mut *transaction)
        .await?;
    let mut receipts = Vec::with_capacity(events.len());
    for (event, value) in events {
        if let ObservationEvent::StateObserved {
            snapshot, members, ..
        } = &event.payload
        {
            validate_snapshot_boundary(
                &mut transaction,
                source_id,
                snapshot,
                position,
                members.is_some(),
            )
            .await?;
        }
        let previous: Option<(i64, bool)> = sqlx::query_as(
                "SELECT e.position, CASE WHEN e.observed_version_id IS NULL THEN e.observation = $3
                         ELSE e.observation = ($3::jsonb #- '{payload,text}')
                          AND v.body IS NOT DISTINCT FROM ($3 #>> '{payload,text}') END
                 FROM journal_events e LEFT JOIN memory_version_content v USING (source_id, position)
                 WHERE e.source_id = $1 AND e.event_id = $2",
            ).bind(source_id).bind(&event.event_id).bind(Json(&value)).fetch_optional(&mut *transaction).await?;
        let declared = manifests
            .get(&event.event_id)
            .map_or(&[][..], Vec::as_slice);
        let committed = match previous {
            Some((previous, true)) => {
                content::verify_manifest_retry(
                    &mut transaction,
                    source_id,
                    &event.event_id,
                    declared,
                )
                .await?;
                previous
            }
            Some((_, false)) => return Err(Error::Conflict),
            None => {
                coverage::check_observation(&mut transaction, source_id, &event).await?;
                if let (Some(run), Some(session)) = (&event.run_id, event.session_id.as_deref()) {
                    bind_run(&mut transaction, run, session).await?;
                }
                position += 1;
                let memory = match &event.payload {
                    ObservationEvent::Mutation {
                        native_id,
                        text: Some(body),
                        ..
                    }
                    | ObservationEvent::StateObserved {
                        native_id: Some(native_id),
                        text: Some(body),
                        ..
                    } => Some((native_id, body)),
                    _ => None,
                };
                let version_id = sqlx::query_scalar::<_, Option<String>>(
                    "INSERT INTO journal_events
                            (position, source_id, event_id, observation, observed_version_id)
                         VALUES ($1, $2, $3, CASE WHEN $5 THEN $4::jsonb #- '{payload,text}' ELSE $4 END,
                                 CASE WHEN $5 THEN gen_random_uuid()::text END)
                         ON CONFLICT DO NOTHING
                         RETURNING observed_version_id",
                )
                .bind(position)
                .bind(source_id)
                .bind(&event.event_id)
                .bind(Json(value))
                .bind(memory.is_some())
                .fetch_optional(&mut *transaction)
                .await?
                .ok_or(Error::Conflict)?;
                if let (Some(version_id), Some((native_id, text))) = (version_id, memory) {
                    sqlx::query(
                        "WITH owned AS (
                             INSERT INTO content_objects (byte_length, chunk_count, sha256,
                                 source_complete, received_chunks, received_bytes, verified, memory_body)
                             VALUES (octet_length($5::text), 1,
                                     encode(sha256(convert_to($5, 'UTF8')), 'hex'),
                                     true, 1, octet_length($5), true, $5)
                             RETURNING content_id
                         ), owner AS (
                             INSERT INTO content_refs (source_id, event_id, field, content_id)
                             SELECT $1, $6, 'memory_body', content_id FROM owned
                         )
                         INSERT INTO memory_versions (source_id, version_id, position, native_id)
                         VALUES ($1, $2, $3, $4)",
                    )
                    .bind(source_id)
                    .bind(version_id)
                    .bind(position)
                    .bind(native_id)
                    .bind(text)
                    .bind(&event.event_id)
                    .execute(&mut *transaction)
                    .await?;
                }
                content::insert_manifests(&mut transaction, source_id, &event.event_id, declared)
                    .await?;
                position
            }
        };
        receipts.push(Receipt {
            event_id: event.event_id,
            position: committed.to_string(),
        });
    }
    for report in gaps {
        coverage::append_report(&mut transaction, source_id, report, &mut position).await?;
    }
    sqlx::query(
        "WITH confirmed AS (
            UPDATE journal_sources SET connection_confirmed = true
             WHERE source_id = $2 AND NOT connection_confirmed AND $3
        )
        UPDATE journal_cursor SET position = $1",
    )
    .bind(position)
    .bind(source_id)
    .bind(app_contact)
    .execute(&mut *transaction)
    .await?;
    transaction.commit().await?;
    Ok(receipts)
}

/// Establish or check the session shared by both registered capture sources.
///
/// The caller holds the Journal append lock for this transaction, so another
/// append cannot establish a different binding between the lookup and insert.
async fn bind_run(
    transaction: &mut PgConnection,
    run_id: &str,
    session_id: &str,
) -> Result<(), Error> {
    let existing: Option<String> =
        sqlx::query_scalar("SELECT session_id FROM run_bindings WHERE run_id = $1")
            .bind(run_id)
            .fetch_optional(&mut *transaction)
            .await?;
    if let Some(bound) = existing {
        return if bound == session_id {
            Ok(())
        } else {
            Err(Error::Conflict)
        };
    }
    sqlx::query("INSERT INTO run_bindings (run_id, session_id) VALUES ($1, $2)")
        .bind(run_id)
        .bind(session_id)
        .execute(transaction)
        .await?;
    Ok(())
}

/// Bind a snapshot's claimed boundary to an existing position and event.
///
/// Use the append transaction's locked position and require the importing
/// source to be a registered Backend Adapter.
async fn validate_snapshot_boundary(
    connection: &mut PgConnection,
    source_id: &str,
    snapshot: &SnapshotBasis,
    position: i64,
    inventory: bool,
) -> Result<(), Error> {
    let through = snapshot
        .through
        .parse::<i64>()
        .map_err(|_| Error::InvalidBatch)?;
    if through > position {
        return Err(Error::InvalidBatch);
    }
    let registered: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM journal_sources WHERE kind = 'backend' AND source_id = $1)",
    )
    .bind(source_id)
    .fetch_one(&mut *connection)
    .await?;
    if !registered {
        return Err(Error::InvalidSource);
    }
    let latest: Option<(String, String, String, i64)> = sqlx::query_as(
        "SELECT source_id, event_id, observation #>> '{payload,kind}', position FROM journal_events
          WHERE position <= $1 ORDER BY position DESC LIMIT 1",
    )
    .bind(through)
    .fetch_optional(connection)
    .await?;
    if latest
        .as_ref()
        .map(|(source, event, _, _)| (source.as_str(), event.as_str()))
        != snapshot
            .through_event
            .as_ref()
            .map(|event| (event.source_id.as_str(), event.event_id.as_str()))
        || inventory
            && !latest
                .is_some_and(|(_, _, kind, position)| kind == "task_started" && position == through)
    {
        return Err(Error::InvalidBatch);
    }
    Ok(())
}
