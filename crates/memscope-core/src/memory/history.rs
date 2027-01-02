//! Fixed-cut observed-version history with authenticated continuations.

use memscope_protocol::coverage::{CaptureGap, RecordedCaptureGap};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::inspection::{
    MemoryHistoryOperation, MemoryHistoryOrder, MemoryHistoryPage, MemoryHistoryRequest,
    MemoryHistoryVersion,
};
use memscope_protocol::observation::{NativeRecordTimes, OperationName};

use super::super::evidence::cursors::{CursorScope, PageRequest};
use crate::{Error, Journal};

const HISTORY_PROJECTION_REVISION: &str = "memory-history-v1";

impl Journal {
    /// Open or continue the observed history of one complete native key.
    ///
    /// The first page freezes the Journal and restore boundaries. Native commit
    /// positions order qualified rows; other rows use receipt order with explicit
    /// fallback evidence. Continuations are authorized again on every read.
    ///
    /// # Errors
    /// Rejects unauthorized or inexact keys, invalid page sizes, cross-scope or
    /// stale cursors, future boundaries, and storage failures.
    pub async fn memory_history_page(
        &self,
        token: &str,
        request: MemoryHistoryRequest,
    ) -> Result<MemoryHistoryPage, Error> {
        self.authorize_read(token)?;
        let native_id = self.exact_native_id(&request.key)?.to_owned();
        let mut snapshot = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *snapshot)
            .await?;
        let (current, restore_generation): (i64, String) =
            sqlx::query_as("SELECT position, identity::text FROM journal_cursor")
                .fetch_one(&mut *snapshot)
                .await?;
        let scope = CursorScope::MemoryHistory {
            source: &self.sources.backend.id,
            native_id: &native_id,
            order: request.order,
            restore_generation: &restore_generation,
            projection_revision: HISTORY_PROJECTION_REVISION,
        };
        let page = PageRequest::open(
            &self.cursor_key,
            scope,
            request.limit,
            request.after.as_deref(),
        )?;
        let through = page.cursor().map_or(current, |cursor| cursor.through);
        if through > current {
            return Err(Error::InvalidCursor);
        }
        let rows = sqlx::query_as::<_, HistoryRow>(include_str!("history.sql"))
            .bind(&self.sources.backend.id)
            .bind(&native_id)
            .bind(order_name(request.order))
            .bind(through)
            .bind(page.cursor().map(|cursor| cursor.before))
            .bind(page.fetch_count())
            .fetch_all(&mut *snapshot)
            .await?;
        let native_order_incomplete = matches!(request.order, MemoryHistoryOrder::Native)
            && sqlx::query_scalar::<_, bool>(
                "SELECT EXISTS (
                     SELECT 1 FROM memory_version_content v
                     JOIN journal_events capture ON capture.position = v.position
                     WHERE v.source_id = $1 AND v.native_id = $2 AND v.position <= $3
                       AND (capture.observation #> '{payload,native_write,position}') IS NULL
                 )",
            )
            .bind(&self.sources.backend.id)
            .bind(&native_id)
            .bind(through)
            .fetch_one(&mut *snapshot)
            .await?;
        let mut gap_rows: Vec<(String, sqlx::types::Json<CaptureGap>)> = sqlx::query_as(
            "SELECT position::text, report FROM journal_capture_gaps
             WHERE source_id = $1 AND position <= $2
             ORDER BY position DESC LIMIT 33",
        )
        .bind(&self.sources.backend.id)
        .bind(through)
        .fetch_all(&mut *snapshot)
        .await?;
        let gaps_truncated = gap_rows.len() > 32;
        gap_rows.truncate(32);
        let gaps = gap_rows
            .into_iter()
            .map(|(position, report)| RecordedCaptureGap {
                position,
                report: report.0,
            })
            .collect();
        let versions = rows
            .into_iter()
            .map(|row| {
                let operation = row
                    .operation_event_id
                    .zip(row.operation_id)
                    .zip(row.operation_name)
                    .map(|((event_id, operation_id), name)| MemoryHistoryOperation {
                        version_id: row.version_id.clone(),
                        reference: EventRef {
                            source_id: row.source_id.clone(),
                            event_id,
                        },
                        operation_id,
                        name: name.0,
                    });
                (
                    row.sequence,
                    (
                        MemoryHistoryVersion {
                            source_id: row.source_id.clone(),
                            version_id: row.version_id,
                            native_id: row.native_id,
                            text: row.text,
                            captured_by: EventRef {
                                source_id: row.source_id,
                                event_id: row.captured_by,
                            },
                            native_times: row.native_times.map(|times| times.0),
                            previous_version_id: row.previous_version_id,
                            order_basis: if row.has_native_order
                                && matches!(request.order, MemoryHistoryOrder::Native)
                            {
                                MemoryHistoryOrder::Native
                            } else {
                                MemoryHistoryOrder::Receipt
                            },
                        },
                        operation,
                    ),
                )
            })
            .collect();
        let (versions, next_cursor) = page.finish(versions, through, &self.cursor_key, scope)?;
        let (versions, operations): (Vec<_>, Vec<_>) = versions.into_iter().unzip();
        let operations = operations.into_iter().flatten().collect();
        Ok(MemoryHistoryPage {
            key: request.key,
            order: request.order,
            restore_generation,
            projection_revision: HISTORY_PROJECTION_REVISION.to_owned(),
            through: through.to_string(),
            next_cursor,
            versions,
            operations,
            gaps,
            gaps_truncated,
            native_order_incomplete,
        })
    }
}

fn order_name(order: MemoryHistoryOrder) -> &'static str {
    match order {
        MemoryHistoryOrder::Native => "native",
        MemoryHistoryOrder::Receipt => "receipt",
    }
}

#[derive(sqlx::FromRow)]
struct HistoryRow {
    sequence: i64,
    source_id: String,
    version_id: String,
    native_id: String,
    text: Option<String>,
    captured_by: String,
    #[sqlx(json(nullable))]
    native_times: Option<sqlx::types::Json<NativeRecordTimes>>,
    previous_version_id: Option<String>,
    has_native_order: bool,
    operation_id: Option<String>,
    operation_event_id: Option<String>,
    #[sqlx(json(nullable))]
    operation_name: Option<sqlx::types::Json<OperationName>>,
}
