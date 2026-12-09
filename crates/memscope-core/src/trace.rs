//! Follow verified Journal evidence from an exact model context to its source.

use memscope_protocol::{MemorySourceTrace, TraceEvent, TraceRecall, TraceStop, TraceVersion};
use sqlx::FromRow;

use crate::{Error, Journal};

/// Decoded nodes from a single consistent Journal read.
#[derive(FromRow)]
struct TraceRow {
    /// Root event selected by its registered source and source-local identity.
    #[sqlx(json)]
    context: TraceEvent,
    /// Verified recall evidence, even before a historical version is available.
    #[sqlx(json(nullable))]
    recall: Option<TraceRecall>,
    /// Immutable stored body from the exact verified write.
    #[sqlx(json(nullable))]
    version: Option<TraceVersion>,
    /// Native write referenced by the original recall slot.
    #[sqlx(json(nullable))]
    write: Option<TraceEvent>,
    /// Extraction linked to the write's native operation within one session.
    #[sqlx(json(nullable))]
    extraction: Option<TraceEvent>,
}

impl Journal {
    /// Reads the verified memory sources for one exact model context event.
    ///
    /// All links are resolved together against the Journal. The recall must
    /// belong to the same task and session and reference the exact fragment.
    /// A linked extraction establishes operation membership, never which
    /// input turn caused a particular write. The read never contacts the Target.
    ///
    /// # Errors
    /// Rejects callers without the Journal read credential. Returns not found
    /// for an unknown source or event and for an event of another kind. Reports
    /// storage errors when the Journal cannot perform the read.
    pub async fn trace_memory_sources(
        &self,
        token: &str,
        source: &str,
        event: &str,
    ) -> Result<MemorySourceTrace, Error> {
        self.authorize_read(token)?;
        if source != self.sources.execution.id {
            return Err(Error::NotFound);
        }

        let row: TraceRow = sqlx::query_as(
            r"SELECT jsonb_build_object(
                         'source_id', context.source_id, 'event_id', context.event_id,
                         'received_at', to_char(context.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')
                     ) AS context,
                     CASE WHEN recall.position IS NOT NULL THEN jsonb_build_object(
                         'event', jsonb_build_object(
                             'source_id', recall.source_id, 'event_id', recall.event_id,
                             'received_at', to_char(recall.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')
                         ), 'position', verified.recall_position
                     ) END AS recall,
                     CASE WHEN write.position IS NOT NULL THEN jsonb_build_object(
                         'version_id', version.version_id, 'text', version.body,
                         'native_times', write.observation #> '{payload,native_times}'
                     ) END AS version,
                     CASE WHEN write.position IS NOT NULL THEN jsonb_build_object(
                         'source_id', write.source_id, 'event_id', write.event_id,
                         'received_at', to_char(write.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')
                     ) END AS write,
                     CASE WHEN extraction.position IS NOT NULL THEN jsonb_build_object(
                         'source_id', extraction.source_id, 'event_id', extraction.event_id,
                         'received_at', to_char(extraction.received_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')
                     ) END AS extraction
                FROM journal_events context
                LEFT JOIN verified_context_recalls verified
                  ON verified.source_id = $1 AND verified.context_event_id = $2
                 AND verified.retrieval_source_id = $3
                LEFT JOIN journal_events recall ON recall.position = verified.retrieval_position
                LEFT JOIN memory_versions version
                  ON version.source_id = verified.retrieval_source_id
                 AND version.version_id = verified.version_id
                LEFT JOIN journal_events write
                  ON write.position = version.position
                 AND write.source_id = version.source_id
                 AND write.observation #>> '{payload,kind}' = 'mutation'
                LEFT JOIN journal_events extraction
                  ON extraction.source_id = write.source_id
                 AND extraction.operation_id = write.operation_id
                 AND extraction.observation ->> 'session_id' = write.observation ->> 'session_id'
                 AND extraction.observation #>> '{payload,kind}' = 'operation'
                 AND extraction.observation #>> '{payload,name}' = 'extract'
               WHERE context.source_id = $1 AND context.event_id = $2
                 AND context.observation #>> '{payload,kind}' = 'context_use'",
        )
        .bind(source)
        .bind(event)
        .bind(&self.sources.backend.id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)?;

        let stop = match (&row.recall, &row.write, &row.extraction) {
            (None, _, _) => Some(TraceStop::RecallUnverified),
            (_, None, _) => Some(TraceStop::VersionUnverified),
            (_, _, None) => Some(TraceStop::ExtractionUnavailable),
            (_, _, Some(_)) => None,
        };
        Ok(MemorySourceTrace {
            context: row.context,
            recall: row.recall,
            version: row.version,
            write: row.write,
            extraction: row.extraction,
            stop,
        })
    }
}
