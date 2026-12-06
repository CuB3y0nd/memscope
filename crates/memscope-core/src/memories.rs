//! Authorized queries about observed versions and current memory state.

use serde::Serialize;
use sqlx::Row;

use crate::{Error, Journal, SOURCE, authorize};

/// The latest native state supported by the Journal's evidence.
#[derive(Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum ObservedHead {
    /// The recorded evidence cannot establish which version is current.
    Unknown {
        /// What prevents the Journal from establishing a current version.
        reason: HeadUncertainty,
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

impl Journal {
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

    /// Resolves the known current state of the native identity behind an exact version.
    ///
    /// # Errors
    /// Rejects unauthorized or unknown versions and reports storage failure.
    pub async fn observed_head(&self, token: &str, id: &str) -> Result<ObservedHead, Error> {
        authorize(token, &self.read_token)?;
        let multiple_writes: bool = sqlx::query_scalar(
            "SELECT EXISTS (
                SELECT 1 FROM memory_versions other
                 WHERE other.source_id = anchor.source_id
                   AND other.native_id = anchor.native_id
                   AND other.version_id <> anchor.version_id
            )
            FROM memory_versions anchor
            WHERE anchor.source_id = $1 AND anchor.version_id = $2",
        )
        .bind(SOURCE)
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
        Ok(ObservedHead::Unknown { reason })
    }
}
