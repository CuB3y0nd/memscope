//! Authorized operations on the local observation Journal.

mod cursors;
mod runs;

pub use runs::{MemoryUse, MemoryUsePage, RunContext, RunEvidence, RunResult, VerifiedRecall};

use memscope_protocol::{EventBatch, Observation, ObservationEvent};
use serde::Serialize;
use sqlx::Row;
use sqlx::postgres::{PgPool, PgPoolOptions};
use sqlx::types::Json;
use subtle::ConstantTimeEq;

const SOURCE: &str = "support-demo";

/// Errors a transport can report without exposing database internals.
#[derive(Debug, thiserror::Error)]
pub enum Error {
    /// Credentials do not grant the requested operation.
    #[error("unauthorized")]
    Unauthorized,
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

/// A committed position for an observation in an accepted batch.
#[derive(Serialize)]
pub struct Receipt {
    /// The submitted source-local event UUID.
    pub event_id: String,
    /// Journal position encoded as a decimal string.
    pub position: String,
}

/// A persisted observation and the versions resolved for its recall slots.
#[derive(Serialize)]
pub struct JournalEvent {
    /// Registered source that reported the event.
    pub source_id: String,
    /// Journal position encoded as a decimal string.
    pub position: String,
    /// UTC server receipt time.
    pub received_at: String,
    /// The stored observation.
    pub observation: Observation,
    /// An immutable version per recall slot when its provenance is verified.
    pub recall_versions: Vec<Option<String>>,
}

/// One immutable observed version of a native memory.
#[derive(Serialize)]
pub struct ObservedVersion {
    /// Reporting source.
    pub source_id: String,
    /// Immutable version identifier within the local project.
    pub version_id: String,
    /// Native identity in the source.
    pub native_id: String,
    /// Frozen text observed at the write boundary.
    pub text: String,
    /// Source event that captured this version.
    pub captured_by: String,
}

/// The single-project Journal used by the local Reference Target.
#[derive(Clone)]
pub struct Journal {
    pool: PgPool,
    ingest_token: String,
    read_token: String,
    cursor_key: [u8; 32],
}

impl Journal {
    /// Connects to PostgreSQL and installs the Journal schema on the first start.
    ///
    /// # Errors
    /// Returns an error for invalid credentials, an unavailable database, or a migration failure.
    pub async fn open(url: &str, ingest_token: String, read_token: String) -> Result<Self, Error> {
        if ingest_token.len() < 24 || read_token.len() < 24 || ingest_token == read_token {
            return Err(Error::Unauthorized);
        }
        let pool = PgPoolOptions::new().max_connections(8).connect(url).await?;
        sqlx::migrate!().run(&pool).await?;
        Ok(Self {
            pool,
            ingest_token,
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

    /// Appends a batch atomically. Identical retries reuse their committed positions.
    ///
    /// # Errors
    /// Rejects unauthorized, invalid, or conflicting batches, and reports storage failure.
    pub async fn append(&self, token: &str, batch: EventBatch) -> Result<Vec<Receipt>, Error> {
        authorize(token, &self.ingest_token)?;
        if !matches!(batch.schema_version, 1 | 2)
            || !(1..=32).contains(&batch.events.len())
            || batch.events.iter().any(|event| {
                (batch.schema_version == 1 && event.payload.run_id().is_some()) || !valid(event)
            })
        {
            return Err(Error::InvalidBatch);
        }
        let events = batch
            .events
            .into_iter()
            .map(|event| {
                let value = serde_json::to_value(&event)?;
                Ok((event, value))
            })
            .collect::<Result<Vec<_>, Error>>()?;
        let mut transaction = self.pool.begin().await?;
        let mut position: i64 =
            sqlx::query_scalar("SELECT position FROM journal_cursor FOR UPDATE")
                .fetch_one(&mut *transaction)
                .await?;
        let mut receipts = Vec::with_capacity(events.len());
        for (event, value) in events {
            let previous: Option<(i64, bool)> = sqlx::query_as(
                "SELECT position, observation = $3 FROM journal_events WHERE source_id = $1 AND event_id = $2",
            ).bind(SOURCE).bind(&event.event_id).bind(Json(&value)).fetch_optional(&mut *transaction).await?;
            let committed = match previous {
                Some((previous, true)) => previous,
                Some((_, false)) => return Err(Error::Conflict),
                None => {
                    position += 1;
                    let inserted = sqlx::query(
                        "INSERT INTO journal_events (position, source_id, event_id, observation)
                         SELECT $1, $2, $3, $4
                         WHERE $5::text IS NULL OR NOT EXISTS (
                             SELECT 1 FROM journal_events
                             WHERE source_id = $2 AND run_id = $5
                               AND observation ->> 'session_id' <> $6
                         )
                         ON CONFLICT DO NOTHING",
                    )
                    .bind(position)
                    .bind(SOURCE)
                    .bind(&event.event_id)
                    .bind(Json(value))
                    .bind(event.payload.run_id())
                    .bind(event.session_id.as_deref())
                    .execute(&mut *transaction)
                    .await?
                    .rows_affected();
                    if inserted == 0 {
                        return Err(Error::Conflict);
                    }
                    if let ObservationEvent::Mutation { native_id, text } = event.payload {
                        sqlx::query("INSERT INTO memory_versions (source_id, version_id, position, native_id, body) VALUES ($1, $2, $3, $4, $5)")
                            .bind(SOURCE).bind(&event.event_id).bind(position).bind(native_id).bind(text)
                            .execute(&mut *transaction).await?;
                    }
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

    /// Reads up to 100 recent events, or an exact event when an ID is specified.
    ///
    /// Callers opt into run observations to receive the extended event vocabulary.
    ///
    /// # Errors
    /// Rejects an unauthorized caller and reports storage failure.
    pub async fn events(
        &self,
        token: &str,
        reference: Option<(&str, &str)>,
        include_runs: bool,
    ) -> Result<Vec<JournalEvent>, Error> {
        authorize(token, &self.read_token)?;
        let id = match reference {
            Some((SOURCE, id)) => Some(id),
            Some(_) => return Err(Error::NotFound),
            None => None,
        };
        let rows = sqlx::query(
            r"SELECT e.source_id, e.position::text AS position, e.observation,
                     to_char(e.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS received_at,
                     COALESCE((SELECT jsonb_agg(v.version_id ORDER BY hit.ordinality)
                         FROM jsonb_array_elements(COALESCE(e.observation #> '{payload,hits}', '[]'))
                              WITH ORDINALITY AS hit(value, ordinality)
                         LEFT JOIN memory_versions v ON v.source_id = e.source_id
                              AND v.version_id = hit.value ->> 'mutation_event_id'
                              AND v.native_id = hit.value ->> 'native_id'
                              AND v.body = hit.value ->> 'text'), '[]') AS recall_versions
                FROM (SELECT * FROM journal_events WHERE source_id = $1
                      AND ($2::text IS NULL OR event_id = $2)
                      AND ($3 OR run_id IS NULL)
                      ORDER BY position DESC LIMIT 100) e
                ORDER BY e.position DESC",
        ).bind(SOURCE).bind(id).bind(include_runs).fetch_all(&self.pool).await?;
        rows.into_iter()
            .map(|row| {
                Ok(JournalEvent {
                    source_id: row.try_get("source_id")?,
                    position: row.try_get("position")?,
                    received_at: row.try_get("received_at")?,
                    observation: serde_json::from_value(row.try_get("observation")?)?,
                    recall_versions: serde_json::from_value(row.try_get("recall_versions")?)?,
                })
            })
            .collect()
    }

    /// Reads recent observed versions, or the version with the given exact ID.
    ///
    /// # Errors
    /// Rejects an unauthorized caller and reports storage failure.
    pub async fn versions(
        &self,
        token: &str,
        id: Option<&str>,
    ) -> Result<Vec<ObservedVersion>, Error> {
        authorize(token, &self.read_token)?;
        let rows = sqlx::query("SELECT source_id, version_id, native_id, body FROM memory_versions WHERE source_id = $1 AND ($2::text IS NULL OR version_id = $2) ORDER BY position DESC LIMIT 100")
            .bind(SOURCE).bind(id).fetch_all(&self.pool).await?;
        rows.into_iter()
            .map(|row| {
                let version_id: String = row.try_get("version_id")?;
                Ok(ObservedVersion {
                    captured_by: version_id.clone(),
                    version_id,
                    source_id: row.try_get("source_id")?,
                    native_id: row.try_get("native_id")?,
                    text: row.try_get("body")?,
                })
            })
            .collect()
    }
}

fn authorize(provided: &str, expected: &str) -> Result<(), Error> {
    if provided.as_bytes().ct_eq(expected.as_bytes()).into() {
        Ok(())
    } else {
        Err(Error::Unauthorized)
    }
}

fn valid(event: &Observation) -> bool {
    let id =
        |value: &str| uuid::Uuid::parse_str(value).is_ok_and(|parsed| parsed.to_string() == value);
    let text = |value: &str, max| !value.is_empty() && value.len() <= max && !value.contains('\0');
    id(&event.event_id)
        && event
            .session_id
            .as_ref()
            .is_none_or(|session| text(session, 128))
        && match &event.payload {
            ObservationEvent::Mutation {
                native_id,
                text: body,
            } => text(native_id, 128) && text(body, 8192),
            ObservationEvent::Retrieval { query, hits } => {
                text(query, 4096)
                    && hits.len() <= 20
                    && hits.iter().all(|hit| {
                        text(&hit.native_id, 128)
                            && text(&hit.text, 8192)
                            && hit.mutation_event_id.as_deref().is_none_or(id)
                    })
            }
            ObservationEvent::CaptureGap { dropped } => *dropped > 0,
            ObservationEvent::ContextUse {
                run_id,
                fragment,
                retrieval,
            } => {
                id(run_id)
                    && event.session_id.is_some()
                    && fragment.as_deref().is_none_or(|value| text(value, 8192))
                    && retrieval.as_ref().is_none_or(|reference| {
                        fragment.is_some()
                            && id(&reference.event_id)
                            && reference.position < 20
                            && text(&reference.native_id, 128)
                    })
            }
            ObservationEvent::TaskResult { run_id, model, .. } => {
                id(run_id) && event.session_id.is_some() && text(model, 128)
            }
        }
}
