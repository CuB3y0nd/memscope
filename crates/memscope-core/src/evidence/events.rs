//! Scoped reads and historical pages of Journal events.

use memscope_protocol::Observation;
use serde::{Deserialize, Serialize};
use sqlx::Row;

use super::content::content_summaries;
use super::cursors::{Cursor, CursorScope, PageRequest};
use crate::journal::sources::authorize;
use crate::{ContentSummary, Error, Journal};

const MAX_OPERATION_WRITES: u8 = 20;
const MAX_DELETION_HISTORY: u8 = 20;
const DELETION_PREVIEW: u8 = 1;

/// A persisted observation and the evidence linked to it.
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
    /// Operation associated with this confirmed write, when available on the event detail.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub operation_event_id: Option<String>,
    /// Failed enclosing memory call, matched independently of any extraction.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub failure_event_id: Option<String>,
    /// Confirmed writes available on an operation's detail.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub operation_writes: Option<OperationWrites>,
    /// Versions captured by writes for the native identity named by a deletion.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub deletion_history: Option<DeletionHistory>,
    /// An immutable version per recall slot when its provenance is verified.
    pub recall_versions: Vec<Option<String>>,
    /// The event admitted one or more separately stored content fields.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub has_content: bool,
    /// Separately stored evidence attached to this event's exact slots.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub contents: Vec<ContentSummary>,
}

/// Bounded set of observed writes attributed to the same native operation.
#[derive(Serialize)]
pub struct OperationWrites {
    /// Immutable versions associated with the operation.
    pub writes: Vec<VersionPreview>,
    /// The detail reached its display limit.
    pub truncated: bool,
}

/// Retained write evidence for a deleted identity at the Journal boundary.
#[derive(Serialize)]
pub struct DeletionHistory {
    /// Versions in reverse Journal receipt order.
    pub versions: Vec<VersionPreview>,
    /// More retained versions exist within the boundary.
    pub truncated: bool,
}

/// A captured version reference and its retained text.
#[derive(Deserialize, Serialize)]
pub struct VersionPreview {
    /// Immutable reference to the captured version.
    pub version_id: String,
    /// Confirmed native text when still available.
    pub text: Option<String>,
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
    /// Resolve one exact event and its recorded field ownership.
    ///
    /// # Errors
    /// Rejects unauthorized callers and unknown references or reports storage failure.
    pub async fn event(
        &self,
        token: &str,
        source: &str,
        event_id: &str,
    ) -> Result<JournalEvent, Error> {
        authorize(token, &self.read_token)?;
        let (_, rows) = self
            .read_events(Some((source, event_id)), true, None, 1)
            .await?;
        let (_, mut event) = rows.into_iter().next().ok_or(Error::NotFound)?;
        event.contents = content_summaries(&self.pool, source, event_id).await?;
        Ok(event)
    }

    /// Opens or continues an event page at a fixed Journal position.
    ///
    /// Pass the read credential and the same run filter on every page. With
    /// no cursor, the Journal chooses the current boundary. With a cursor,
    /// the original boundary limits both listed events and resolved links.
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
            source: &self.sources.backend.id,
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

    /// Read descending receipt positions and derive links at the same cutoff.
    ///
    /// A detail can include up to twenty retained deletion versions. A list
    /// carries one preview, independent of how recently the old write arrived.
    async fn read_events(
        &self,
        reference: Option<(&str, &str)>,
        include_runs: bool,
        cursor: Option<&Cursor>,
        fetch: i64,
    ) -> Result<(i64, Vec<(i64, JournalEvent)>), Error> {
        let deletion_limit = if reference.is_some() {
            MAX_DELETION_HISTORY
        } else {
            DELETION_PREVIEW
        };
        let rows = sqlx::query(
            r"SELECT e.source_id, e.position,
                     CASE WHEN captured.body IS NULL THEN e.observation
                          ELSE jsonb_set(e.observation, '{payload,text}', to_jsonb(captured.body))
                     END AS observation, boundary.through, captured.version_id,
                     EXISTS (SELECT 1 FROM content_refs content
                             WHERE content.source_id = e.source_id
                               AND content.event_id = e.event_id AND content.field <> 'memory_body') AS has_content,
                     to_char(e.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS received_at,
                     (SELECT operation.event_id FROM journal_events operation
                      WHERE $2::text IS NOT NULL AND e.observed_version_id IS NOT NULL
                        AND operation.source_id = e.source_id
                        AND operation.operation_id = e.operation_id
                        AND operation.run_id IS NOT DISTINCT FROM e.run_id
                        AND operation.observation #>> '{payload,kind}' = 'operation'
                        AND operation.observation #>> '{payload,name}' = 'extract'
                        AND operation.observation ->> 'session_id' = e.observation ->> 'session_id'
                        AND (e.observation #>> '{payload,extraction_event_id}' IS NULL
                             OR (operation.event_id = e.observation #>> '{payload,extraction_event_id}'
                                 AND operation.observation #>> '{payload,status}' = 'returned'
                                 AND operation.producer_id = e.producer_id
                                 AND operation.producer_epoch = e.producer_epoch
                                 AND operation.producer_sequence < e.producer_sequence))
                        AND operation.position <= boundary.through) AS operation_event_id,
                     (SELECT failure.event_id FROM journal_events failure
                      WHERE $2::text IS NOT NULL AND e.observation #>> '{payload,kind}' = 'mutation'
                        AND failure.source_id = e.source_id AND failure.operation_id = e.operation_id
                        AND failure.observation #>> '{payload,kind}' = 'operation'
                        AND failure.observation #>> '{payload,name}' = 'memory'
                        AND failure.run_id IS NOT DISTINCT FROM e.run_id
                        AND failure.session_id IS NOT DISTINCT FROM e.session_id
                        AND failure.position <= boundary.through) AS failure_event_id,
                     CASE WHEN $2::text IS NOT NULL
                            AND e.observation #>> '{payload,kind}' = 'operation'
                            AND e.observation #>> '{payload,name}' = 'extract'
                       THEN COALESCE((SELECT jsonb_agg(jsonb_build_object(
                                  'version_id', link.version_id, 'text', link.text
                                ) ORDER BY link.position)
                             FROM (
                               SELECT v.version_id, v.body AS text, writes.position
                               FROM journal_events writes
                               JOIN memory_version_content v ON v.source_id = writes.source_id
                                    AND v.position = writes.position
                               WHERE writes.source_id = e.source_id
                                 AND writes.operation_id = e.operation_id
                                 AND writes.run_id IS NOT DISTINCT FROM e.run_id
                                 AND writes.observed_version_id IS NOT NULL
                                 AND writes.observation ->> 'session_id' = e.observation ->> 'session_id'
                                 AND (writes.observation #>> '{payload,extraction_event_id}' IS NULL
                                      OR (e.event_id = writes.observation #>> '{payload,extraction_event_id}'
                                          AND e.observation #>> '{payload,status}' = 'returned'
                                          AND writes.producer_id = e.producer_id
                                          AND writes.producer_epoch = e.producer_epoch
                                          AND e.producer_sequence < writes.producer_sequence))
                                 AND writes.position <= boundary.through
                               ORDER BY writes.position LIMIT $7
                             ) link), '[]') END AS operation_writes,
                     CASE WHEN e.observation #>> '{payload,kind}' = 'mutation'
                            AND e.observation #>> '{payload,change}' = 'delete'
                       THEN COALESCE((SELECT jsonb_agg(jsonb_build_object(
                                  'version_id', history.version_id, 'text', history.body
                                ) ORDER BY history.position DESC)
                             FROM (
                               SELECT v.version_id, v.body, v.position
                               FROM memory_version_content v
                               JOIN journal_events captured ON captured.position = v.position
                               WHERE v.source_id = e.source_id
                                 AND v.native_id = e.observation #>> '{payload,native_id}'
                                 AND v.position <= boundary.through
                                 AND captured.observation #>> '{payload,kind}' = 'mutation'
                               ORDER BY v.position DESC LIMIT $8
                             ) history), '[]') END AS deletion_history,
                     COALESCE((SELECT jsonb_agg(hit.version_id ORDER BY hit.ordinality)
                         FROM resolve_recall_slots(
                             e.source_id, e.position, e.observation #> '{payload,hits}', 0, boundary.through
                         ) hit), '[]') AS recall_versions
                FROM (SELECT COALESCE($4::bigint, position) AS through FROM journal_cursor) boundary
                LEFT JOIN LATERAL (
                    SELECT * FROM journal_events
                     WHERE ($1::text IS NULL OR source_id = $1)
                       AND ($2::text IS NULL OR event_id = $2)
                       AND ($3 OR (observation #>> '{payload,kind}' NOT IN ('task_started', 'context_use', 'task_result')
                            AND (observation #>> '{payload,name}') IS DISTINCT FROM 'tool'))
                       AND position <= boundary.through
                       AND ($5::bigint IS NULL OR position < $5)
                     ORDER BY position DESC LIMIT $6
                ) e ON true
                LEFT JOIN memory_version_content captured
                  ON captured.source_id = e.source_id AND captured.position = e.position
                ORDER BY e.position DESC",
        )
        .bind(reference.map(|(source, _)| source))
        .bind(reference.map(|(_, id)| id))
        .bind(include_runs)
        .bind(cursor.map(|value| value.through))
        .bind(cursor.map(|value| value.before))
        .bind(fetch)
        .bind(i64::from(MAX_OPERATION_WRITES) + 1)
        .bind(i64::from(deletion_limit) + 1)
        .fetch_all(&self.pool)
        .await?;
        let through = rows.first().ok_or(Error::NotFound)?.try_get("through")?;
        let mut events = Vec::with_capacity(rows.len());
        for row in rows {
            if let Some(position) = row.try_get::<Option<i64>, _>("position")? {
                let operation_writes = row
                    .try_get::<Option<sqlx::types::Json<Vec<VersionPreview>>>, _>(
                        "operation_writes",
                    )?
                    .map(|sqlx::types::Json(mut writes)| {
                        let truncated = writes.len() > usize::from(MAX_OPERATION_WRITES);
                        writes.truncate(usize::from(MAX_OPERATION_WRITES));
                        OperationWrites { writes, truncated }
                    });
                let deletion_history = row
                    .try_get::<Option<sqlx::types::Json<Vec<VersionPreview>>>, _>(
                        "deletion_history",
                    )?
                    .map(|sqlx::types::Json(mut versions)| {
                        let truncated = versions.len() > usize::from(deletion_limit);
                        versions.truncate(usize::from(deletion_limit));
                        DeletionHistory {
                            versions,
                            truncated,
                        }
                    });
                events.push((
                    position,
                    JournalEvent {
                        source_id: row.try_get("source_id")?,
                        position: position.to_string(),
                        received_at: row.try_get("received_at")?,
                        observation: serde_json::from_value(row.try_get("observation")?)?,
                        observed_version_id: row.try_get("version_id")?,
                        operation_event_id: row.try_get("operation_event_id")?,
                        failure_event_id: row.try_get("failure_event_id")?,
                        operation_writes,
                        deletion_history,
                        recall_versions: serde_json::from_value(row.try_get("recall_versions")?)?,
                        has_content: row.try_get("has_content")?,
                        contents: Vec::new(),
                    },
                ));
            }
        }
        Ok((through, events))
    }
}
