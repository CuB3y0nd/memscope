//! Authorized queries about observed versions and current memory state.

use memscope_protocol::{EventRef, NativeRecordTimes};
use serde::Serialize;
use sqlx::FromRow;

use crate::{Error, Journal};

/// The latest native state supported by the Journal's evidence.
#[derive(Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum ObservedHead {
    /// The recorded evidence cannot establish which version is current.
    Unknown {
        /// What prevents the Journal from establishing a current version.
        reason: HeadUncertainty,
        /// Last recorded deletion for the exact native identity in this source.
        #[serde(skip_serializing_if = "Option::is_none")]
        deletion: Option<EventRef>,
    },
}

/// Why the Journal cannot identify a record's current observed version.
#[derive(Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HeadUncertainty {
    /// This source has no verified current baseline for the record.
    NoVerifiedBaseline,
    /// Multiple versions exist without evidence of their native write order.
    UnorderedWrites,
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
    /// Frozen text observed at the write boundary.
    pub text: String,
    /// Source event that captured this version.
    pub captured_by: String,
    /// Native creation and modification times reported in the original write.
    #[sqlx(json(nullable))]
    #[serde(skip_serializing_if = "Option::is_none")]
    pub native_times: Option<NativeRecordTimes>,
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
                    e.observation #> '{payload,native_times}' AS native_times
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
    /// # Errors
    /// Rejects unauthorized or unknown versions and reports storage failure.
    pub async fn version(&self, token: &str, id: &str) -> Result<ObservedVersion, Error> {
        self.authorize_read(token)?;
        sqlx::query_as(
            "SELECT v.source_id, v.version_id, v.native_id, v.body AS text, e.event_id AS captured_by,
                    e.observation #> '{payload,native_times}' AS native_times
             FROM memory_versions v
             JOIN journal_events e ON e.position = v.position AND e.source_id = v.source_id
             WHERE v.source_id = $1 AND v.version_id = $2",
        )
        .bind(&self.sources.backend.id)
        .bind(id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)
    }

    /// Resolves the known current state of the native identity behind an exact version.
    ///
    /// # Errors
    /// Rejects unauthorized or unknown versions and reports storage failure.
    pub async fn observed_head(&self, token: &str, id: &str) -> Result<ObservedHead, Error> {
        self.authorize_read(token)?;
        let (multiple_writes, deletion_id): (bool, Option<String>) = sqlx::query_as(
            "SELECT EXISTS (
                SELECT 1 FROM memory_versions other
                 WHERE other.source_id = anchor.source_id
                   AND other.native_id = anchor.native_id
                   AND other.version_id <> anchor.version_id
            ), deletion.event_id
            FROM memory_versions anchor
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

        // The mutation capture contract attests to a write, without a native order or baseline.
        let reason = if multiple_writes {
            HeadUncertainty::UnorderedWrites
        } else {
            HeadUncertainty::NoVerifiedBaseline
        };
        let deletion = deletion_id.map(|event_id| EventRef {
            source_id: self.sources.backend.id.clone(),
            event_id,
        });
        Ok(ObservedHead::Unknown { reason, deletion })
    }
}
