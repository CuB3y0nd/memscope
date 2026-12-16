//! Owner release of reviewed evidence. No Target, Analyst or browser can publish.

use memscope_protocol::review::{Behavior, Fidelity, MemoryReview};
use memscope_protocol::review::{ReviewDetail, ReviewInbox, ReviewSummary};
use serde::Deserialize;
use sqlx::postgres::PgPoolOptions;
use sqlx::types::Json;
use uuid::Uuid;

use super::assess;
use crate::{Error, Journal};

/// The home page lists recent publications. Older releases retain direct links.
const MAX_INBOX_ENTRIES: u16 = 20;

/// Small inbox projection that avoids decoding or returning the full trials.
type SummaryRow = (Uuid, String, Json<Fidelity>, Json<Behavior>);

/// The local verifier retains the full receipt, original evidence and approvals.
/// Only the digest identifies that receipt across retries and a later comparison.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReviewPublication {
    /// Local SHA-256 of the independent source receipt, never returned to readers.
    source_digest: String,
    /// Exact content approved for release through the Workbench.
    evidence: MemoryReview,
}

impl ReviewPublication {
    /// Explicitly release these exact excerpts to readers of one Journal.
    ///
    /// The owner is the attesting party for the offline verification. Core
    /// checks the release shape and derives the outcome without opening private
    /// artifacts. The sole allowed addition is a first complete comparison for
    /// exactly the same previously published risk.
    ///
    /// # Errors
    /// Invalid evidence, a changed or withdrawn publication and inaccessible
    /// storage fail without publishing a partial comparison.
    pub async fn publish(mut self, database: &str) -> Result<Uuid, Error> {
        if self.source_digest.len() != 64
            || !self
                .source_digest
                .bytes()
                .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let behavior = assess(&self.evidence)?;
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(database)
            .await?;
        let mut tx = pool.begin().await?;
        let id = Uuid::new_v4();
        let inserted = sqlx::query(
            "INSERT INTO memory_reviews
                 (id, source_digest, evidence, behavior, compared_at, compared_by)
             VALUES ($1, $2, $3, $4, CASE WHEN $5 THEN CURRENT_TIMESTAMP END,
                     CASE WHEN $5 THEN current_user END)
             ON CONFLICT (source_digest) DO NOTHING",
        )
        .bind(id)
        .bind(&self.source_digest)
        .bind(Json(&self.evidence))
        .bind(Json(&behavior))
        .bind(self.evidence.comparison.is_some())
        .execute(&mut *tx)
        .await?;
        if inserted.rows_affected() == 1 {
            tx.commit().await?;
            return Ok(id);
        }
        let (id, Json(existing)) = sqlx::query_as::<_, (Uuid, Json<MemoryReview>)>(
            "SELECT id, evidence FROM memory_reviews
             WHERE source_digest = $1 AND withdrawn_at IS NULL FOR UPDATE",
        )
        .bind(&self.source_digest)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(Error::Conflict)?;
        if existing != self.evidence {
            let Some(comparison) = self.evidence.comparison.take() else {
                return Err(Error::Conflict);
            };
            if self.evidence != existing {
                return Err(Error::Conflict);
            }
            self.evidence.comparison = Some(comparison);
            sqlx::query(
                "UPDATE memory_reviews SET evidence = $2, behavior = $3,
                 compared_at = CURRENT_TIMESTAMP, compared_by = current_user WHERE id = $1",
            )
            .bind(id)
            .bind(Json(self.evidence))
            .bind(Json(behavior))
            .execute(&mut *tx)
            .await?;
        }
        tx.commit().await?;
        Ok(id)
    }

    /// Withdraw one exact review and discard its Workbench copy.
    ///
    /// # Errors
    /// Fails if the Journal is unavailable or the identity was never published.
    pub async fn withdraw(database: &str, id: Uuid) -> Result<(), Error> {
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(database)
            .await?;
        let update = sqlx::query(
            "UPDATE memory_reviews SET withdrawn_at = COALESCE(withdrawn_at, CURRENT_TIMESTAMP),
             evidence = NULL, behavior = NULL WHERE id = $1",
        )
        .bind(id)
        .execute(&pool)
        .await?;
        if update.rows_affected() == 0 {
            return Err(Error::NotFound);
        }
        Ok(())
    }
}

impl Journal {
    /// Read the latest owner publications without returning private receipts
    /// or loading the full text of each trial into the browser.
    ///
    /// # Errors
    /// Rejects an invalid read credential or inaccessible storage.
    pub async fn memory_reviews(&self, token: &str) -> Result<ReviewInbox, Error> {
        self.authorize_read(token)?;
        let mut entries = sqlx::query_as::<_, SummaryRow>(
            "SELECT id, evidence->>'title', evidence->'verdict', behavior
             FROM memory_reviews WHERE withdrawn_at IS NULL ORDER BY publication DESC LIMIT $1",
        )
        .bind(i64::from(MAX_INBOX_ENTRIES) + 1)
        .fetch_all(&self.pool)
        .await?;
        let truncated = entries.len() > usize::from(MAX_INBOX_ENTRIES);
        entries.truncate(usize::from(MAX_INBOX_ENTRIES));
        Ok(ReviewInbox {
            reviews: entries
                .into_iter()
                .map(|(id, title, Json(verdict), Json(behavior))| ReviewSummary {
                    id,
                    title,
                    verdict,
                    behavior,
                })
                .collect(),
            truncated,
        })
    }

    /// Resolve only a currently visible review under the local read grant.
    ///
    /// # Errors
    /// Unknown, malformed and withdrawn identities all produce not found.
    pub async fn memory_review(&self, token: &str, id: &str) -> Result<ReviewDetail, Error> {
        self.authorize_read(token)?;
        let id = Uuid::parse_str(id).map_err(|_| Error::NotFound)?;
        let (Json(evidence), Json(behavior)) = sqlx::query_as::<
            _,
            (Json<MemoryReview>, Json<Behavior>),
        >(
            "SELECT evidence, behavior FROM memory_reviews WHERE id = $1 AND withdrawn_at IS NULL",
        )
        .bind(id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)?;
        Ok(ReviewDetail {
            id,
            evidence,
            behavior,
        })
    }
}
