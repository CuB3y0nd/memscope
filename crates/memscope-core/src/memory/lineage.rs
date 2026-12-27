//! Bounded traversal of verified native transitions within one Journal cut.

use memscope_protocol::evidence::{EventRef, JournalPosition, MemoryKey};
use serde::Serialize;

use crate::{Error, Journal};

const MAX_HOPS: u8 = 8;

/// Verified neighbors around one exact observed version.
#[derive(Serialize)]
pub struct VersionLineage {
    /// The inclusive Journal cut used for both traversal directions.
    pub through: String,
    /// Captures in native order, including the requested version.
    pub versions: Vec<LineageCapture>,
    /// At least one verified neighbor lies outside the requested radius.
    pub limited: bool,
}

/// Evidence for a version in the verified chain.
#[derive(Serialize, sqlx::FromRow)]
pub struct LineageCapture {
    /// Immutable identifier under the selected backend source.
    pub version_id: String,
    /// Event that recorded the version.
    #[sqlx(json)]
    pub captured_by: EventRef,
    /// Original session when observed.
    pub session_id: Option<String>,
    /// Journal receipt time, which can differ from native write order.
    pub received_at: String,
    /// Immediate verified predecessor in the returned chain.
    pub previous_version_id: Option<String>,
    /// This capture claimed a predecessor which could not be verified at the cut.
    pub unverified_predecessor: bool,
}

impl Journal {
    /// Return only verified native neighbors of the authorized observed version.
    ///
    /// The optional key requires the same exact native identity as an MCP
    /// memory reference. The query reads structural evidence without bodies.
    ///
    /// # Errors
    /// Rejects an unauthorized caller, invalid radius, or unavailable version/cut.
    pub async fn version_lineage(
        &self,
        token: &str,
        version_id: &str,
        key: Option<&MemoryKey>,
        through: Option<JournalPosition>,
        maximum_hops: Option<u8>,
    ) -> Result<VersionLineage, Error> {
        self.authorize_read(token)?;
        let hops = maximum_hops.unwrap_or(4);
        if !(1..=MAX_HOPS).contains(&hops) {
            return Err(Error::InvalidEvidenceRequest);
        }
        let native_id = key.map(|key| self.exact_native_id(key)).transpose()?;
        let rows = sqlx::query_as::<_, LineageRow>(include_str!("lineage.sql"))
            .bind(&self.sources.backend.id)
            .bind(version_id)
            .bind(native_id)
            .bind(through.map(JournalPosition::get))
            .bind(i32::from(hops))
            .fetch_all(&self.pool)
            .await?;
        let first = rows.first().ok_or(Error::NotFound)?;
        Ok(VersionLineage {
            through: first.through.to_string(),
            limited: first.limited,
            versions: rows.into_iter().map(|row| row.capture).collect(),
        })
    }
}

#[derive(sqlx::FromRow)]
struct LineageRow {
    through: i64,
    limited: bool,
    #[sqlx(flatten)]
    capture: LineageCapture,
}
