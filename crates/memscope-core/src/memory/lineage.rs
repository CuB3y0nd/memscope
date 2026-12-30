//! Bounded native transitions and published cross-record changes within one Journal cut.

use memscope_protocol::evidence::{EventRef, JournalPosition, MemoryKey};
use memscope_protocol::finding::FindingRef;
use serde::{Deserialize, Serialize};

use crate::{Error, Journal};

const MAX_HOPS: u8 = 8;
const MAX_CHANGES: u8 = 4;

/// Verified neighbors around one exact observed version.
#[derive(Serialize)]
pub struct VersionLineage {
    /// The inclusive Journal cut used for both traversal directions.
    pub through: String,
    /// Captures in native order, including the requested version.
    pub versions: Vec<LineageCapture>,
    /// Published, separately verified cross-record changes for the exact anchor.
    pub changes: Vec<LineageChange>,
    /// At least one verified relation lies outside the requested bounds.
    pub limited: bool,
}

/// A later authorized change that left a distinct earlier record in conflict.
#[derive(Serialize, sqlx::FromRow)]
pub struct LineageChange {
    /// Version the Finding identifies as inconsistent with the later notice.
    #[sqlx(json)]
    pub earlier: ChangeCapture,
    /// Actual distinct write from the change. Presence does not prove retirement.
    #[sqlx(json)]
    pub replacement: ChangeCapture,
    /// Published source of the change.
    #[sqlx(json)]
    pub notice: EventRef,
    /// Exact independent decision for this relationship.
    #[sqlx(json)]
    pub finding: FindingRef,
}

/// A structural reference to one write in a published change.
#[derive(Deserialize, Serialize)]
pub struct ChangeCapture {
    /// Exact observed version.
    pub version_id: String,
    /// Captured write, in its original session and source.
    pub captured_by: EventRef,
    /// Original session, when observed.
    pub session_id: Option<String>,
    /// Journal receipt time.
    pub received_at: String,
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
    /// Return verified native neighbors and published cross-record changes.
    ///
    /// The optional key requires the same exact native identity as an MCP
    /// memory reference. The response contains structural references only.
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
        let mut tx = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        let rows = sqlx::query_as::<_, LineageRow>(include_str!("lineage.sql"))
            .bind(&self.sources.backend.id)
            .bind(version_id)
            .bind(native_id)
            .bind(through.map(JournalPosition::get))
            .bind(i32::from(hops))
            .fetch_all(&mut *tx)
            .await?;
        let first = rows.first().ok_or(Error::NotFound)?;
        let mut changes = sqlx::query_as::<_, LineageChange>(include_str!("lineage_changes.sql"))
            .bind(&self.sources.backend.id)
            .bind(version_id)
            .bind(first.through)
            .bind(i64::from(MAX_CHANGES + 1))
            .fetch_all(&mut *tx)
            .await?;
        let limited = first.limited || changes.len() > usize::from(MAX_CHANGES);
        changes.truncate(usize::from(MAX_CHANGES));
        tx.commit().await?;
        Ok(VersionLineage {
            through: first.through.to_string(),
            limited,
            versions: rows.into_iter().map(|row| row.capture).collect(),
            changes,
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
