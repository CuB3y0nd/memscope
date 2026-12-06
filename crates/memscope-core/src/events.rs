//! Scoped reads and historical pages of Journal events.

use memscope_protocol::Observation;
use serde::Serialize;
use sqlx::Row;

use crate::cursors::{Cursor, CursorScope, MAX_PAGE_SIZE, PageRequest};
use crate::{Error, Journal, authorize};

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
    /// Version created by this capture, when the Journal can resolve it.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub observed_version_id: Option<String>,
    /// An immutable version per recall slot when its provenance is verified.
    pub recall_versions: Vec<Option<String>>,
}

/// Events visible at a fixed Journal knowledge boundary.
#[derive(Serialize)]
pub struct EventPage {
    /// Recorded events in descending Journal position.
    pub events: Vec<JournalEvent>,
    /// Inclusive Journal position encoded as a decimal string.
    pub through: String,
    /// Opaque continuation when older events remain within the boundary.
    pub next_cursor: Option<String>,
}

impl Journal {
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
            Some((source, id)) if source == self.source_id => Some(id),
            Some(_) => return Err(Error::NotFound),
            None => None,
        };
        let (_, rows) = self
            .read_events(id, include_runs, None, i64::from(MAX_PAGE_SIZE))
            .await?;
        Ok(rows.into_iter().map(|(_, event)| event).collect())
    }

    /// Opens or continues an event page at a fixed Journal position.
    ///
    /// # Errors
    /// Rejects unauthorized callers, invalid limits or continuations, and storage failures.
    pub async fn event_page(
        &self,
        token: &str,
        include_runs: bool,
        limit: Option<u8>,
        after: Option<&str>,
    ) -> Result<EventPage, Error> {
        authorize(token, &self.read_token)?;
        let scope = CursorScope::Timeline {
            source: &self.source_id,
            include_runs,
        };
        let page = PageRequest::open(&self.cursor_key, scope, limit, after)?;
        let (through, rows) = self
            .read_events(None, include_runs, page.cursor(), page.fetch_count())
            .await?;
        let (events, next_cursor) = page.finish(rows, through, &self.cursor_key, scope)?;
        Ok(EventPage {
            events,
            through: through.to_string(),
            next_cursor,
        })
    }

    async fn read_events(
        &self,
        id: Option<&str>,
        include_runs: bool,
        cursor: Option<&Cursor>,
        fetch: i64,
    ) -> Result<(i64, Vec<(i64, JournalEvent)>), Error> {
        let rows = sqlx::query(
            r"SELECT e.source_id, e.position, e.observation, boundary.through, captured.version_id,
                     to_char(e.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS received_at,
                     COALESCE((SELECT jsonb_agg(v.version_id ORDER BY hit.ordinality)
                         FROM jsonb_array_elements(COALESCE(e.observation #> '{payload,hits}', '[]'))
                              WITH ORDINALITY AS hit(value, ordinality)
                         LEFT JOIN journal_events write ON write.source_id = e.source_id
                              AND write.event_id = hit.value ->> 'mutation_event_id'
                         LEFT JOIN memory_versions v ON v.source_id = write.source_id
                              AND v.position = write.position
                              AND v.native_id = hit.value ->> 'native_id'
                              AND v.body = hit.value ->> 'text'
                              AND v.position <= boundary.through), '[]') AS recall_versions
                FROM (SELECT COALESCE($4::bigint, position) AS through FROM journal_cursor) boundary
                LEFT JOIN LATERAL (
                    SELECT * FROM journal_events
                     WHERE source_id = $1
                       AND ($2::text IS NULL OR event_id = $2)
                       AND ($3 OR run_id IS NULL)
                       AND position <= boundary.through
                       AND ($5::bigint IS NULL OR position < $5)
                     ORDER BY position DESC LIMIT $6
                ) e ON true
                LEFT JOIN memory_versions captured
                  ON captured.source_id = e.source_id AND captured.position = e.position
                ORDER BY e.position DESC",
        )
        .bind(&self.source_id)
        .bind(id)
        .bind(include_runs)
        .bind(cursor.map(|value| value.through))
        .bind(cursor.map(|value| value.before))
        .bind(fetch)
        .fetch_all(&self.pool)
        .await?;
        let through = rows.first().ok_or(Error::NotFound)?.try_get("through")?;
        let mut events = Vec::with_capacity(rows.len());
        for row in rows {
            if let Some(position) = row.try_get::<Option<i64>, _>("position")? {
                events.push((
                    position,
                    JournalEvent {
                        source_id: row.try_get("source_id")?,
                        position: position.to_string(),
                        received_at: row.try_get("received_at")?,
                        observation: serde_json::from_value(row.try_get("observation")?)?,
                        observed_version_id: row.try_get("version_id")?,
                        recall_versions: serde_json::from_value(row.try_get("recall_versions")?)?,
                    },
                ));
            }
        }
        Ok((through, events))
    }
}
