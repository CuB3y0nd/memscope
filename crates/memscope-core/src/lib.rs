//! Authorized operations on the local observation Journal.

mod capabilities;
mod checks;
mod content;
mod cursors;
mod events;
mod memories;
mod runs;
mod search;
mod snapshots;
mod sources;
mod transitions;

pub use capabilities::{BackendObservation, BackendProfile, RegisteredSources};
pub use checks::{
    CheckError, CheckEvidence, CheckObservation, CheckOutcome, CheckResult, ClaimCoverage,
    CurrentFactSpecification, FactReference, RuleReference, check_current_fact,
};
pub use content::{ContentChunk, ContentStatus, ContentSummary};
pub use events::{DeletionHistory, EventPage, JournalEvent, OperationWrites, VersionPreview};
pub use memories::{HeadUncertainty, ObservedHead, ObservedVersion, VerifiedSnapshot};
pub use runs::{
    MemoryUse, MemoryUsePage, RecordedRecall, RecordedRecallHit, RunContext, RunEvidence,
    RunRecalls, RunResult, RunStart, VerifiedRecall,
};
pub use snapshots::{SnapshotError, import_snapshot};
pub use sources::{AuthenticationAuthority, CaptureSource, CaptureSources};
pub use transitions::NativeWriteScope;

use std::{net::IpAddr, sync::Arc};

use memscope_protocol::{
    CapturedText, EventBatch, MutationKind, Observation, ObservationEvent, OperationStatus,
};
use serde::Serialize;
use sources::{authorize, valid_source_id};
use sqlx::postgres::{PgConnectOptions, PgPool, PgPoolOptions};
use sqlx::types::Json;

/// Byte limit for captured memory text and encoded task output.
const MAX_CAPTURED_CONTENT_BYTES: usize = 8192;
/// Maximum UTF-8 byte length for an individual captured text fragment.
const MAX_TEXT_FRAGMENT_BYTES: usize = 4096;

/// Errors a transport can report without exposing database internals.
#[derive(Debug, thiserror::Error)]
pub enum Error {
    /// Credentials do not grant the requested operation.
    #[error("unauthorized")]
    Unauthorized,
    /// The configured observation source is invalid.
    #[error("invalid observation source")]
    InvalidSource,
    /// This local preview database is already bound to different source grants.
    #[error("observation sources do not match the local Journal")]
    SourceMismatch,
    /// An observation is invalid or exceeds this interface's declared bounds.
    #[error("invalid observation batch")]
    InvalidBatch,
    /// An event identity or task binding conflicts with stored evidence.
    #[error("event identity or task binding already has different evidence")]
    Conflict,
    /// The requested page size exceeds the supported range.
    #[error("invalid page size")]
    InvalidPageSize,
    /// The page query parameters could not be decoded.
    #[error("invalid page query")]
    InvalidPageQuery,
    /// The memory search query is missing, empty, or exceeds its character limit.
    #[error("invalid memory search query")]
    InvalidSearchQuery,
    /// The Journal did not complete the search within its database deadline.
    #[error("search timed out")]
    SearchTimedOut,
    /// The continuation is unavailable, altered, or belongs to another query.
    #[error("invalid page cursor")]
    InvalidCursor,
    /// The requested observation is unavailable in this source.
    #[error("not found")]
    NotFound,
    /// Storage could not complete the operation.
    #[error("journal unavailable")]
    Storage(#[from] sqlx::Error),
    /// The Journal schema could not be brought up to date.
    #[error("journal migration failed")]
    Migration(#[from] sqlx::migrate::MigrateError),
    /// Stored evidence could not be decoded.
    #[error("invalid journal data")]
    Json(#[from] serde_json::Error),
}

/// Resolve database options allowed by local-only administrative operations.
///
/// The socket or an explicit loopback address defines the local boundary.
fn local_database_options(url: &str) -> Result<Option<PgConnectOptions>, Error> {
    let options = url.parse::<PgConnectOptions>()?;
    let local = options.get_socket().is_some()
        || options
            .get_host()
            .parse::<IpAddr>()
            .is_ok_and(|address| address.is_loopback());
    Ok(local.then_some(options))
}

/// A committed position for an observation in an accepted batch.
#[derive(Serialize)]
pub struct Receipt {
    /// The submitted source-local event UUID.
    pub event_id: String,
    /// Journal position encoded as a decimal string.
    pub position: String,
}

/// The local Journal scoped to one Target and execution environment.
#[derive(Clone)]
pub struct Journal {
    /// Shared pool for the Target's event log and read indexes.
    pool: PgPool,
    /// Registered grants for the Backend Adapter and Execution Hook.
    sources: Arc<CaptureSources>,
    /// Credential required by the read interface.
    read_token: String,
    /// Per-instance key that authenticates continuation tokens.
    cursor_key: [u8; 32],
}

impl Journal {
    /// Verifies the local Journal read credential without accessing storage.
    ///
    /// # Errors
    /// Returns an authorization error for credentials without read access.
    pub fn authorize_read(&self, token: &str) -> Result<(), Error> {
        authorize(token, &self.read_token)
    }

    /// Opens the local Journal and registers its two observation sources.
    ///
    /// An existing database keeps the registered source identities and evidence grants.
    ///
    /// # Errors
    /// Returns an error for invalid credentials or source, conflicting source history, unavailable
    /// storage, or a failed migration.
    pub async fn open(
        url: &str,
        sources: CaptureSources,
        read_token: String,
    ) -> Result<Self, Error> {
        sources.validate(&read_token)?;
        let pool = PgPoolOptions::new().max_connections(8).connect(url).await?;
        sqlx::migrate!().run(&pool).await?;
        sources.register(&pool).await?;
        Ok(Self {
            pool,
            sources: Arc::new(sources),
            read_token,
            cursor_key: rand::random(),
        })
    }

    /// Checks that the Journal can query its storage.
    ///
    /// # Errors
    /// Returns a storage error when PostgreSQL cannot serve the check.
    pub async fn check_storage(&self) -> Result<(), Error> {
        sqlx::query_scalar::<_, i64>("SELECT position FROM journal_cursor")
            .fetch_one(&self.pool)
            .await?;
        Ok(())
    }

    /// Appends observations and ownership declarations or a batch of content chunks.
    /// Identical observation retries reuse their committed positions. A content-only
    /// batch returns no observation receipts.
    ///
    /// # Errors
    /// Rejects unauthorized, invalid, or conflicting batches, and reports storage failure.
    pub async fn append(&self, token: &str, batch: EventBatch) -> Result<Vec<Receipt>, Error> {
        let (kind, source_id) = self.sources.ingest(token)?;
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
            || (batch.events.is_empty() && batch.contents.is_empty())
            || batch.events.iter().any(|event| !valid(event))
        {
            return Err(Error::InvalidBatch);
        }
        if batch.events.is_empty() {
            content::append_chunks(&self.pool, source_id, batch.contents).await?;
            return Ok(Vec::new());
        }
        let manifests = content::validate_manifests(&batch.events, batch.contents)?;
        append_observations(&self.pool, source_id, batch.events, &manifests).await
    }
}

/// Commit authorized observations and index their versions in one transaction.
///
/// The caller validates the ingest grant or administrative authority. The
/// transaction checks snapshot boundaries, records content ownership, and
/// reuses receipts for identical retries.
async fn append_observations(
    pool: &PgPool,
    source_id: &str,
    observations: Vec<Observation>,
    manifests: &content::EventManifests,
) -> Result<Vec<Receipt>, Error> {
    let events = observations
        .into_iter()
        .map(|event| {
            let value = serde_json::to_value(&event)?;
            Ok((event, value))
        })
        .collect::<Result<Vec<_>, Error>>()?;
    let mut transaction = pool.begin().await?;
    let mut position: i64 = sqlx::query_scalar("SELECT position FROM journal_cursor FOR UPDATE")
        .fetch_one(&mut *transaction)
        .await?;
    let mut receipts = Vec::with_capacity(events.len());
    for (event, value) in events {
        if let ObservationEvent::StateObserved { snapshot, .. } = &event.payload {
            snapshots::validate_boundary(&mut transaction, source_id, snapshot, position).await?;
        }
        let previous: Option<(i64, bool)> = sqlx::query_as(
                "SELECT position, observation = $3 FROM journal_events WHERE source_id = $1 AND event_id = $2",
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
                position += 1;
                let memory = match &event.payload {
                    ObservationEvent::Mutation {
                        native_id,
                        text: Some(body),
                        ..
                    }
                    | ObservationEvent::StateObserved {
                        native_id,
                        text: body,
                        ..
                    } => Some((native_id, body)),
                    _ => None,
                };
                let version_id = sqlx::query_scalar::<_, Option<String>>(
                    "INSERT INTO journal_events
                            (position, source_id, event_id, observation, observed_version_id)
                         SELECT $1, $2, $3, $4,
                                CASE WHEN $7 THEN gen_random_uuid()::text END
                         WHERE $5::text IS NULL OR NOT EXISTS (
                             SELECT 1 FROM journal_events
                             WHERE source_id = $2 AND run_id = $5
                               AND observation ->> 'session_id' <> $6
                         )
                         ON CONFLICT DO NOTHING
                         RETURNING observed_version_id",
                )
                .bind(position)
                .bind(source_id)
                .bind(&event.event_id)
                .bind(Json(value))
                .bind(event.payload.execution_run_id())
                .bind(event.session_id.as_deref())
                .bind(memory.is_some())
                .fetch_optional(&mut *transaction)
                .await?
                .ok_or(Error::Conflict)?;
                if let (Some(version_id), Some((native_id, text))) = (version_id, memory) {
                    sqlx::query("INSERT INTO memory_versions (source_id, version_id, position, native_id, body) VALUES ($1, $2, $3, $4, $5)")
                            .bind(source_id).bind(version_id).bind(position).bind(native_id).bind(text)
                            .execute(&mut *transaction).await?;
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
    sqlx::query("UPDATE journal_cursor SET position = $1")
        .bind(position)
        .execute(&mut *transaction)
        .await?;
    transaction.commit().await?;
    Ok(receipts)
}

/// Check a canonical source-local UUID before using it as an evidence reference.
fn valid_event_id(value: &str) -> bool {
    uuid::Uuid::parse_str(value).is_ok_and(|parsed| parsed.to_string() == value)
}

/// Compare a computed digest with its lowercase hexadecimal representation.
fn digest_matches(digest: &[u8], expected: &str) -> bool {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    digest
        .iter()
        .flat_map(|byte| [HEX[usize::from(byte >> 4)], HEX[usize::from(byte & 0xf)]])
        .eq(expected.bytes())
}

/// Check the storage bounds of a captured fragment, if text was available.
fn valid_fragment(content: &CapturedText) -> bool {
    content
        .text()
        .is_none_or(|value| value.len() <= MAX_TEXT_FRAGMENT_BYTES && !value.contains('\0'))
}

/// Check the identity, payload bounds, and field combinations for live ingest.
fn valid(event: &Observation) -> bool {
    let text = |value: &str, max| !value.is_empty() && value.len() <= max && !value.contains('\0');
    valid_event_id(&event.event_id)
        && event
            .session_id
            .as_ref()
            .is_none_or(|session| text(session, 128))
        && event.operation_id.as_deref().is_none_or(|operation| {
            valid_event_id(operation)
                && event.session_id.is_some()
                && matches!(
                    event.payload,
                    ObservationEvent::Operation { .. } | ObservationEvent::Mutation { .. }
                )
        })
        && event.authentication.as_ref().is_none_or(|evidence| {
            let subject = &evidence.principal.subject;
            (1..=128).contains(&subject.len()) && !subject.chars().any(char::is_control)
        })
        && match &event.payload {
            ObservationEvent::Operation {
                status,
                inputs,
                output,
                ..
            } => {
                event.operation_id.is_some()
                    && (matches!(status, OperationStatus::Returned) || output.text().is_none())
                    && [
                        &inputs.new_messages,
                        &inputs.recent_messages,
                        &inputs.existing_memories,
                        output,
                    ]
                    .into_iter()
                    .all(valid_fragment)
            }
            ObservationEvent::Mutation {
                native_id,
                change,
                text: body,
                native_times,
                native_write,
            } => match change {
                MutationKind::Delete => {
                    text(native_id, 128)
                        && body.is_none()
                        && native_times.is_none()
                        && native_write.is_none()
                }
                MutationKind::Write => {
                    text(native_id, 128)
                        && body
                            .as_deref()
                            .is_some_and(|body| text(body, MAX_CAPTURED_CONTENT_BYTES))
                        && native_write.as_ref().is_none_or(|evidence| {
                            transitions::valid_write(
                                evidence,
                                &event.event_id,
                                event.operation_id.as_deref(),
                            )
                        })
                        && native_times.as_ref().is_none_or(|times| {
                            (times.created_at.is_some() || times.updated_at.is_some())
                                && [times.created_at.as_deref(), times.updated_at.as_deref()]
                                    .into_iter()
                                    .flatten()
                                    .all(|value| {
                                        value.len() <= 35
                                            && value.parse::<jiff::Timestamp>().is_ok()
                                    })
                        })
                }
            },
            ObservationEvent::Retrieval {
                run_id,
                query,
                hits,
            } => {
                run_id
                    .as_deref()
                    .is_none_or(|run| valid_event_id(run) && event.session_id.is_some())
                    && text(query, 4096)
                    && hits.len() <= 20
                    && hits.iter().all(|hit| {
                        text(&hit.native_id, 128)
                            && text(&hit.text, MAX_CAPTURED_CONTENT_BYTES)
                            && hit.mutation_event_id.as_deref().is_none_or(valid_event_id)
                    })
            }
            ObservationEvent::CaptureGap { dropped } => *dropped > 0,
            ObservationEvent::StateObserved { .. } => false,
            ObservationEvent::TaskStarted { run_id, input } => {
                valid_event_id(run_id) && event.session_id.is_some() && valid_fragment(input)
            }
            ObservationEvent::ContextUse {
                run_id,
                fragment,
                retrieval,
            } => {
                valid_event_id(run_id)
                    && event.session_id.is_some()
                    && fragment
                        .as_deref()
                        .is_none_or(|value| text(value, MAX_CAPTURED_CONTENT_BYTES))
                    && retrieval.as_ref().is_none_or(|reference| {
                        fragment.is_some()
                            && valid_source_id(&reference.source_id)
                            && valid_event_id(&reference.event_id)
                            && reference.position < 20
                            && text(&reference.native_id, 128)
                    })
            }
            ObservationEvent::TaskResult {
                run_id,
                model,
                output,
                ..
            } => {
                valid_event_id(run_id)
                    && event.session_id.is_some()
                    && model.as_deref().is_none_or(|value| text(value, 128))
                    && output.as_ref().is_none_or(|value| {
                        serde_json::to_vec(value)
                            .is_ok_and(|bytes| bytes.len() <= MAX_CAPTURED_CONTENT_BYTES)
                    })
            }
        }
}
