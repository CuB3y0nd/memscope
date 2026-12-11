//! Authorized queries about observed versions and current memory state.

use memscope_protocol::{EventRef, NativeRecordTimes};
use serde::Serialize;
use sqlx::{FromRow, Row};

use crate::cursors::{Cursor, CursorScope, PageRequest};
use crate::{Error, Journal, authorize};

/// The latest native state supported by the Journal's evidence.
#[derive(Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum ObservedHead {
    /// State established at a snapshot with no later conflicting evidence.
    KnownAtSnapshot {
        /// Immutable evidence and the point in time it establishes.
        snapshot: VerifiedSnapshot,
    },
    /// The recorded evidence cannot establish which version is current.
    Unknown {
        /// What prevents the Journal from establishing a current version.
        reason: HeadUncertainty,
        /// Last recorded deletion for the exact native identity in this source.
        #[serde(skip_serializing_if = "Option::is_none")]
        deletion: Option<EventRef>,
        /// Earlier verified evidence when a later change could affect it.
        #[serde(skip_serializing_if = "Option::is_none")]
        snapshot: Option<VerifiedSnapshot>,
    },
}

/// The immutable, time-bounded evidence for a known observation.
#[derive(Serialize)]
pub struct VerifiedSnapshot {
    /// The event that recorded the snapshot version.
    pub event: EventRef,
    /// Verified snapshot capture time.
    pub captured_at: String,
}

/// Why the Journal cannot identify a record's current observed version.
#[derive(Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HeadUncertainty {
    /// This source has no verified current baseline for the record.
    NoVerifiedBaseline,
    /// Multiple versions exist without evidence of their native write order.
    UnorderedWrites,
    /// Other evidence arrived past a verified snapshot's Journal boundary.
    UnverifiedAfterSnapshot,
}

/// Inputs to the current-state decision for one exact version's native record.
///
/// Later evidence is evaluated against the captured Journal boundary.
#[derive(FromRow)]
struct HeadEvidence {
    event_id: String,
    snapshot_at: Option<String>,
    multiple_writes: bool,
    later_evidence: bool,
    deletion_id: Option<String>,
}

/// One immutable observed version of a native memory.
#[derive(FromRow, Serialize)]
pub struct ObservedVersion {
    /// Reporting source.
    pub source_id: String,
    /// Immutable observation identifier within this source.
    pub version_id: String,
    /// Native identity in the source.
    pub native_id: String,
    /// Frozen text from the version's write or snapshot observation.
    pub text: String,
    /// Source event that captured this version.
    pub captured_by: String,
    /// Native creation and modification times reported in the original write.
    #[sqlx(json(nullable))]
    #[serde(skip_serializing_if = "Option::is_none")]
    pub native_times: Option<NativeRecordTimes>,
    /// Exact preceding version when the Journal verified the direct relationship.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub previous_version_id: Option<String>,
}

/// Retained observations of one native identity at a fixed Journal boundary.
#[derive(Serialize)]
pub struct MemoryHistoryPage {
    /// Versions in descending Journal receipt order.
    pub versions: Vec<ObservedVersion>,
    /// Inclusive Journal knowledge boundary encoded as a decimal string.
    pub through: String,
    /// Opaque continuation, when older versions exist within the boundary.
    pub next_cursor: Option<String>,
}

impl Journal {
    /// Reads the 100 most recently observed versions.
    ///
    /// # Errors
    /// Rejects an unauthorized caller and reports storage failure.
    pub async fn versions(&self, token: &str) -> Result<Vec<ObservedVersion>, Error> {
        self.authorize_read(token)?;
        Ok(sqlx::query_as(
            "SELECT v.source_id, v.version_id, v.native_id, v.body AS text, e.event_id AS captured_by,
                    e.observation #> '{payload,native_times}' AS native_times,
                    NULL::text AS previous_version_id
             FROM memory_versions v
             JOIN journal_events e ON e.position = v.position AND e.source_id = v.source_id
             WHERE v.source_id = $1 ORDER BY v.position DESC LIMIT 100",
        )
        .bind(&self.sources.backend.id)
        .fetch_all(&self.pool)
        .await?)
    }

    /// Resolves one exact historical version from the local source.
    ///
    /// Use the Journal-assigned version ID. The result preserves the original
    /// text and capture event even after further observations of the record.
    ///
    /// # Errors
    /// Rejects unauthorized or unknown versions and reports storage failure.
    pub async fn version(&self, token: &str, id: &str) -> Result<ObservedVersion, Error> {
        self.authorize_read(token)?;
        sqlx::query_as(
            "SELECT v.source_id, v.version_id, v.native_id, v.body AS text, e.event_id AS captured_by,
                    e.observation #> '{payload,native_times}' AS native_times,
                    transition.previous_version_id
             FROM memory_versions v
             JOIN journal_events e ON e.position = v.position AND e.source_id = v.source_id
             LEFT JOIN verified_version_transitions transition
                    ON transition.source_id = v.source_id AND transition.position = v.position
             WHERE v.source_id = $1 AND v.version_id = $2",
        )
        .bind(&self.sources.backend.id)
        .bind(id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)
    }

    /// Opens or continues the observed history of an exact version's native identity.
    ///
    /// Rows use descending Journal receipt positions, including distinct versions
    /// with identical text. The first page fixes the boundary used by every
    /// continuation. Receipt order does not establish native update order.
    ///
    /// # Errors
    /// Rejects unauthorized or unknown versions, invalid limits or cursors, and storage failures.
    pub async fn memory_history_page(
        &self,
        token: &str,
        id: &str,
        limit: Option<u8>,
        after: Option<&str>,
    ) -> Result<MemoryHistoryPage, Error> {
        authorize(token, &self.read_token)?;
        let native_id = sqlx::query_scalar::<_, String>(
            "SELECT native_id FROM memory_versions WHERE source_id = $1 AND version_id = $2",
        )
        .bind(&self.sources.backend.id)
        .bind(id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)?;
        let scope = CursorScope::MemoryHistory {
            source: &self.sources.backend.id,
            native_id: &native_id,
        };
        let page = PageRequest::open(&self.cursor_key, scope, limit, after)?;
        let (through, rows) = self
            .read_memory_history(id, &native_id, page.cursor(), page.fetch_count())
            .await?;
        let (versions, next_cursor) = page.finish(rows, through, &self.cursor_key, scope)?;
        Ok(MemoryHistoryPage {
            versions,
            through: through.to_string(),
            next_cursor,
        })
    }

    /// Read one bounded history page and resolve its evidence at the same cutoff.
    async fn read_memory_history(
        &self,
        id: &str,
        native_id: &str,
        cursor: Option<&Cursor>,
        fetch: i64,
    ) -> Result<(i64, Vec<(i64, ObservedVersion)>), Error> {
        let rows = sqlx::query(
            r"SELECT history.position, history.source_id, history.version_id, history.native_id,
                     history.text, history.captured_by, history.native_times,
                     history.previous_version_id,
                     COALESCE($3::bigint, watermark.position) AS through
                FROM memory_versions anchor
                CROSS JOIN journal_cursor watermark
                LEFT JOIN LATERAL (
                    SELECT v.position, v.source_id, v.version_id, v.native_id, v.body AS text,
                           capture.event_id AS captured_by,
                           capture.observation #> '{payload,native_times}' AS native_times,
                           transition.previous_version_id
                      FROM memory_versions v
                      JOIN journal_events capture
                        ON capture.source_id = v.source_id AND capture.position = v.position
                      LEFT JOIN LATERAL (
                          SELECT earlier.observed_version_id AS previous_version_id
                            FROM journal_events later
                            JOIN journal_events earlier
                              ON earlier.source_id = later.source_id
                             AND earlier.event_id = later.observation #>> '{payload,native_write,previous,event_id}'
                             AND earlier.observation #>> '{payload,native_id}' = later.observation #>> '{payload,native_id}'
                             AND earlier.observation #>> '{payload,native_write,native_scope}'
                                 = later.observation #>> '{payload,native_write,native_scope}'
                             AND earlier.observation #>> '{payload,native_write,scope_lifecycle}'
                                 = later.observation #>> '{payload,native_write,scope_lifecycle}'
                             AND earlier.observation #>> '{payload,native_write,position}'
                                 = later.observation #>> '{payload,native_write,previous,position}'
                             AND earlier.observation #>> '{payload,text}'
                                 = later.observation #>> '{payload,native_write,previous,text}'
                           WHERE later.source_id = v.source_id AND later.position = v.position
                             AND later.observation #> '{payload,native_write,previous}' IS NOT NULL
                             AND earlier.position <= COALESCE($3::bigint, watermark.position)
                             AND NOT EXISTS (
                                 SELECT 1
                                   FROM journal_events intervening
                                  WHERE intervening.source_id = later.source_id
                                    AND intervening.position <= COALESCE($3::bigint, watermark.position)
                                    AND intervening.observation #>> '{payload,native_id}' = later.observation #>> '{payload,native_id}'
                                    AND intervening.observation #> '{payload,native_write}' IS NOT NULL
                                    AND (intervening.observation #>> '{payload,native_write,position}')::numeric
                                        > (earlier.observation #>> '{payload,native_write,position}')::numeric
                                    AND (intervening.observation #>> '{payload,native_write,position}')::numeric
                                        < (later.observation #>> '{payload,native_write,position}')::numeric
                             )
                      ) transition ON true
                     WHERE v.source_id = anchor.source_id
                       AND v.native_id = $4
                       AND v.position <= COALESCE($3::bigint, watermark.position)
                       AND ($5::bigint IS NULL OR v.position < $5::bigint)
                     ORDER BY v.position DESC
                     LIMIT $6
                ) history ON true
               WHERE anchor.source_id = $1 AND anchor.version_id = $2
                 AND anchor.native_id = $4
                 AND anchor.position <= COALESCE($3::bigint, watermark.position)
               ORDER BY history.position DESC",
        )
        .bind(&self.sources.backend.id)
        .bind(id)
        .bind(cursor.map(|value| value.through))
        .bind(native_id)
        .bind(cursor.map(|value| value.before))
        .bind(fetch)
        .fetch_all(&self.pool)
        .await?;
        let through = rows.first().ok_or(Error::NotFound)?.try_get("through")?;
        let mut versions = Vec::with_capacity(rows.len());
        for row in rows {
            if let Some(position) = row.try_get::<Option<i64>, _>("position")? {
                let native_times = row
                    .try_get::<Option<sqlx::types::Json<NativeRecordTimes>>, _>("native_times")?
                    .map(|times| times.0);
                versions.push((
                    position,
                    ObservedVersion {
                        source_id: row.try_get("source_id")?,
                        version_id: row.try_get("version_id")?,
                        native_id: row.try_get("native_id")?,
                        text: row.try_get("text")?,
                        captured_by: row.try_get("captured_by")?,
                        native_times,
                        previous_version_id: row.try_get("previous_version_id")?,
                    },
                ));
            }
        }
        Ok((through, versions))
    }

    /// Resolves the known current state of the native identity behind an exact version.
    ///
    /// An available snapshot establishes the record at its verified time.
    /// Later relevant evidence can make its current state uncertain, while
    /// the original snapshot remains available for investigation.
    ///
    /// # Errors
    /// Rejects unauthorized or unknown versions and reports storage failure.
    pub async fn observed_head(&self, token: &str, id: &str) -> Result<ObservedHead, Error> {
        self.authorize_read(token)?;
        let evidence: HeadEvidence = sqlx::query_as(
            "SELECT capture.event_id,
                    capture.observation #>> '{payload,snapshot,captured_at}' AS snapshot_at,
                    EXISTS (
                SELECT 1 FROM memory_versions other
                 JOIN journal_events write ON write.position = other.position
                 WHERE other.source_id = anchor.source_id
                   AND other.native_id = anchor.native_id
                   AND other.version_id <> anchor.version_id
                   AND write.observation #>> '{payload,kind}' = 'mutation'
            ) AS multiple_writes,
            EXISTS (
                SELECT 1 FROM journal_events later
                WHERE later.source_id = anchor.source_id
                  AND later.position > (capture.observation #>> '{payload,snapshot,through}')::bigint
                  AND later.position <> anchor.position
                  AND (
                      later.observation #>> '{payload,kind}' = 'capture_gap'
                      OR (
                        later.observation #>> '{payload,kind}' IN ('mutation', 'state_observed')
                        AND later.observation #>> '{payload,native_id}' = anchor.native_id
                      )
                  )
            ) AS later_evidence,
            deletion.event_id AS deletion_id
            FROM memory_versions anchor
            JOIN journal_events capture ON capture.position = anchor.position
            LEFT JOIN LATERAL (
                SELECT event_id
                FROM journal_events e
                WHERE e.source_id = anchor.source_id
                  AND e.observation #>> '{payload,native_id}' = anchor.native_id
                  AND e.observation #>> '{payload,kind}' = 'mutation'
                  AND e.observation #>> '{payload,change}' = 'delete'
                ORDER BY e.position DESC
                LIMIT 1
            ) deletion ON true
            WHERE anchor.source_id = $1 AND anchor.version_id = $2",
        )
        .bind(&self.sources.backend.id)
        .bind(id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)?;

        let event_ref = |event_id| EventRef {
            source_id: self.sources.backend.id.clone(),
            event_id,
        };
        if let Some(captured_at) = evidence.snapshot_at {
            let snapshot = VerifiedSnapshot {
                event: event_ref(evidence.event_id),
                captured_at,
            };
            return Ok(if evidence.later_evidence {
                ObservedHead::Unknown {
                    reason: HeadUncertainty::UnverifiedAfterSnapshot,
                    deletion: None,
                    snapshot: Some(snapshot),
                }
            } else {
                ObservedHead::KnownAtSnapshot { snapshot }
            });
        }

        let reason = if evidence.multiple_writes {
            HeadUncertainty::UnorderedWrites
        } else {
            HeadUncertainty::NoVerifiedBaseline
        };
        Ok(ObservedHead::Unknown {
            reason,
            deletion: evidence.deletion_id.map(event_ref),
            snapshot: None,
        })
    }
}
