//! Project independently reviewed native versions for a local SDK.

use std::time::{Duration, SystemTime, UNIX_EPOCH};

use memscope_protocol::finding::{FindingRef, MemoryProtectionIndex, ReviewedMemoryVersion};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use sqlx::{PgPool, postgres::PgPoolOptions, types::Json};

use crate::Error;

/// Bound the complete projection by the number of matching review decisions.
const MAX_ENTRIES: i64 = 4096;
/// A disconnected or delayed reader must stop using an old index promptly.
const LEASE: Duration = Duration::from_secs(1);

/// Resolve applicable checks and qualified decisions at one committed snapshot.
const INDEX: &str = include_str!("guard.sql");

/// Internal write evidence. The publisher replaces the text with a digest.
#[derive(Deserialize)]
struct Entry {
    native_id: String,
    position: String,
    body: String,
    finding: Option<FindingRef>,
}

/// Reuse one owner connection for a deployment's background protection updates.
pub struct MemoryProtection {
    pool: PgPool,
    backend_source: String,
    execution_source: String,
}

impl MemoryProtection {
    /// Bind the private publisher to the owner's connection and exact sources.
    /// The background reader opens the connection on its first refresh.
    /// # Errors
    /// Reports an invalid database URL.
    pub fn open(
        database: &str,
        backend_source: String,
        execution_source: String,
    ) -> Result<Self, Error> {
        Ok(Self {
            pool: PgPoolOptions::new()
                .max_connections(1)
                .connect_lazy(database)?,
            backend_source,
            execution_source,
        })
    }

    /// Read one complete, consistent snapshot. The lease starts before the
    /// query so a slow query cannot extend the lifetime of stale evidence.
    /// # Errors
    /// Rejects unqualified scopes or an index too large to share in full.
    /// Database and clock errors leave the SDK without a valid snapshot.
    pub async fn refresh(&self) -> Result<MemoryProtectionIndex, Error> {
        let expires_at_ms = (SystemTime::now() + LEASE)
            .duration_since(UNIX_EPOCH)
            .ok()
            .and_then(|duration| u64::try_from(duration.as_millis()).ok())
            .ok_or(Error::Unauthorized)?;
        let (native_scope, scope_lifecycle, Json(entries)): (String, String, Json<Vec<Entry>>) =
            sqlx::query_as(INDEX)
                .bind(&self.backend_source)
                .bind(&self.execution_source)
                .bind(MAX_ENTRIES + 1)
                .fetch_optional(&self.pool)
                .await?
                .ok_or(Error::Unauthorized)?;
        if entries.len() > MAX_ENTRIES as usize {
            return Err(Error::Unauthorized);
        }
        Ok(MemoryProtectionIndex {
            backend_source: self.backend_source.clone(),
            execution_source: self.execution_source.clone(),
            native_scope,
            scope_lifecycle,
            expires_at_ms,
            entries: entries
                .into_iter()
                .map(|entry| ReviewedMemoryVersion {
                    native_id: entry.native_id,
                    position: entry.position,
                    body_sha256: Sha256::digest(entry.body)
                        .iter()
                        .map(|byte| format!("{byte:02x}"))
                        .collect(),
                    finding: entry.finding,
                })
                .collect(),
        })
    }
}
