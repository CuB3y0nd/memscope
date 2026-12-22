//! Project independently reviewed native versions for a local SDK.

use std::time::{Duration, SystemTime, UNIX_EPOCH};

use memscope_protocol::check::CheckRef;
use memscope_protocol::finding::{FindingRef, MemoryProtectionIndex, ReviewedMemoryVersion};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use sqlx::{PgPool, postgres::PgPoolOptions, types::Json};

use crate::Error;

/// Bound the complete projection by the number of matching review decisions.
const MAX_ENTRIES: i64 = 4096;
/// A disconnected or delayed reader must stop using an old index promptly.
const LEASE: Duration = Duration::from_secs(1);

/// Use only final results on the exact write at the checked cut. A current
/// public violation can veto a pass. Versions outside the projection have
/// no positive decision, including writes that have yet to reach the Journal.
const INDEX: &str = "
    SELECT b.native_write_scope AS native_scope, b.native_write_lifecycle AS scope_lifecycle,
           COALESCE((SELECT jsonb_agg(to_jsonb(entry)) FROM (
               SELECT version.native_id,
                      write.observation #>> '{payload,native_write,position}' AS position,
                      version.body, review.finding
               FROM (
                   SELECT f.source_id, f.version_id,
                          jsonb_build_object('id', r.finding_id, 'revision', r.revision::text) AS finding
                   FROM current_reviewed_memory_writes f
                   JOIN finding_revisions r ON r.revision = f.finding_revision
                   WHERE f.source_id = b.source_id
                   UNION ALL
                   SELECT w.source_id, w.version_id, NULL::jsonb
                   FROM check_registrations r
                   JOIN reviewable_write_sources w
                     ON w.source_id = r.source_id AND w.write_event_id = r.event_id
                   CROSS JOIN LATERAL (
                       SELECT a.result, a.through FROM check_attempts a
                       WHERE a.registration_id = r.registration_id
                       ORDER BY a.created_at DESC, a.attempt_id DESC LIMIT 1
                   ) latest
                   WHERE r.approval_id = approved.approval_id AND r.source_id = b.source_id
                     AND latest.result ->> 'outcome' = 'satisfied'
                     AND latest.result -> 'gaps' = '[]'::jsonb
                     AND w.write_position > approved.approved_through
                     AND w.write_position <= latest.through AND w.extraction_position <= latest.through
               ) review
               JOIN memory_version_content version
                 ON version.source_id = review.source_id AND version.version_id = review.version_id
               JOIN journal_events write ON write.position = version.position
               WHERE review.source_id = b.source_id AND version.body IS NOT NULL
                 AND write.observation #>> '{payload,native_write,native_scope}' = b.native_write_scope
                 AND write.observation #>> '{payload,native_write,scope_lifecycle}' = b.native_write_lifecycle
                 AND write.observation #>> '{payload,native_write,position}' IS NOT NULL
               LIMIT $5
           ) entry), '[]') AS entries
    FROM journal_sources b
    JOIN journal_sources e ON e.source_id = $2 AND e.kind = 'execution'
    JOIN check_bindings approved ON approved.source_id = b.source_id AND approved.approval_id = $3
      AND approved.revision::text = $4 AND approved.registered_check = 'source_fidelity'
      AND NOT approved.private AND approved.continuous_through IS NOT NULL
      AND approved.revoked_at IS NULL AND approved.superseded_through IS NULL
    WHERE b.source_id = $1 AND b.kind = 'backend'
      AND b.backend_profile -> 'observations' ? 'recall_revision'
      AND b.native_write_scope IS NOT NULL AND b.native_write_lifecycle IS NOT NULL";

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
    check: CheckRef,
}

impl MemoryProtection {
    /// Bind the private publisher to the owner's connection, sources and check.
    /// The background reader opens the connection on its first refresh.
    /// # Errors
    /// Reports an invalid database URL.
    pub fn open(
        database: &str,
        backend_source: String,
        execution_source: String,
        check: CheckRef,
    ) -> Result<Self, Error> {
        Ok(Self {
            pool: PgPoolOptions::new()
                .max_connections(1)
                .connect_lazy(database)?,
            backend_source,
            execution_source,
            check,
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
                .bind(&self.check.id)
                .bind(&self.check.revision)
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
