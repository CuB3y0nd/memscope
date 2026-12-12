//! Paginated reads of verified uses of an immutable memory version.

use serde::Serialize;
use sqlx::Row;

use super::cursors::{Cursor, CursorScope, PageRequest};
use crate::journal::sources::authorize;
use crate::{Error, Journal};

/// A captured model request linked to the exact memory version it used.
#[derive(Serialize)]
pub struct MemoryUse {
    /// Registered Execution Hook source of the run and context event.
    pub source_id: String,
    /// Stable task identifier within the source.
    pub run_id: String,
    /// Session associated with the request.
    pub session_id: Option<String>,
    /// Immutable context event that recorded this use.
    pub context_event_id: String,
    /// Journal position of the context event, encoded as a decimal string.
    pub position: String,
    /// UTC server receipt time of the context event.
    pub received_at: String,
}

/// One page of verified uses at a fixed Journal boundary.
#[derive(Serialize)]
pub struct MemoryUsePage {
    /// Recorded uses in descending Journal position.
    pub uses: Vec<MemoryUse>,
    /// Inclusive Journal knowledge boundary encoded as a decimal string.
    pub through: String,
    /// Opaque continuation, when more uses exist within the boundary.
    pub next_cursor: Option<String>,
}

impl Journal {
    /// Opens a fixed historical page or continues a previous page of verified memory uses.
    ///
    /// # Errors
    /// Rejects unauthorized or unknown versions, invalid limits or cursors, and storage failure.
    pub async fn memory_use_page(
        &self,
        token: &str,
        id: &str,
        limit: Option<u8>,
        after: Option<&str>,
    ) -> Result<MemoryUsePage, Error> {
        authorize(token, &self.read_token)?;
        let scope = CursorScope::MemoryUses {
            source: &self.sources.backend.id,
            version: id,
        };
        let page = PageRequest::open(&self.cursor_key, scope, limit, after)?;
        let (through, rows) = self
            .read_memory_uses(id, page.cursor(), page.fetch_count())
            .await?;
        let (uses, next_cursor) = page.finish(rows, through, &self.cursor_key, scope)?;
        Ok(MemoryUsePage {
            uses,
            through: through.to_string(),
            next_cursor,
        })
    }

    /// Read only context observations that resolve to the exact version.
    ///
    /// Both the recall and submitted context must be visible at the query's
    /// cutoff. The version can exist and have no verified uses.
    async fn read_memory_uses(
        &self,
        id: &str,
        cursor: Option<&Cursor>,
        fetch: i64,
    ) -> Result<(i64, Vec<(i64, MemoryUse)>), Error> {
        let rows = sqlx::query(
            r"SELECT usage.source_id, usage.run_id, usage.session_id, usage.context_event_id,
                     usage.context_position AS position,
                     COALESCE($3::bigint, watermark.position) AS through,
                     to_char(usage.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') AS received_at
                FROM memory_versions version
                JOIN journal_events capture
                  ON capture.source_id = version.source_id AND capture.position = version.position
                CROSS JOIN journal_cursor watermark
                LEFT JOIN LATERAL (
                    SELECT DISTINCT source_id, run_id, session_id, context_event_id, context_position, received_at
                      FROM verified_context_recalls evidence
                     WHERE evidence.retrieval_source_id = version.source_id
                       AND evidence.recall_hits @> jsonb_build_array(
                           jsonb_build_object('mutation_event_id', capture.event_id)
                       )
                       AND evidence.version_id = version.version_id
                       AND evidence.context_position <= COALESCE($3, watermark.position)
                       AND evidence.retrieval_position <= COALESCE($3, watermark.position)
                       AND ($4::bigint IS NULL OR evidence.context_position < $4)
                     ORDER BY context_position DESC
                     LIMIT $5
                ) usage ON true
               WHERE version.source_id = $1 AND version.version_id = $2
                 AND version.position <= COALESCE($3, watermark.position)
               ORDER BY usage.context_position DESC",
        )
        .bind(&self.sources.backend.id)
        .bind(id)
        .bind(cursor.map(|value| value.through))
        .bind(cursor.map(|value| value.before))
        .bind(fetch)
        .fetch_all(&self.pool)
        .await?;
        let through = rows.first().ok_or(Error::NotFound)?.try_get("through")?;
        let mut uses = Vec::with_capacity(rows.len());
        for row in rows {
            if let Some(run_id) = row.try_get("run_id")? {
                let position: i64 = row.try_get("position")?;
                uses.push((
                    position,
                    MemoryUse {
                        source_id: row.try_get("source_id")?,
                        run_id,
                        session_id: row.try_get("session_id")?,
                        context_event_id: row.try_get("context_event_id")?,
                        position: position.to_string(),
                        received_at: row.try_get("received_at")?,
                    },
                ));
            }
        }
        Ok((through, uses))
    }
}
