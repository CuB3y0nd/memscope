//! Register verifiable model exposure for an independently reviewed write.

#[cfg(test)]
mod tests;

use std::time::Duration;

use crate::Journal;

/// Keep the number of changes claimed in one transaction bounded.
const BATCH_SIZE: i64 = 16;
const POLL_INTERVAL: Duration = Duration::from_millis(500);

impl Journal {
    /// Track new evidence for current memory-integrity Findings while serving.
    ///
    /// The worker only records verified evidence links. It runs after ingestion
    /// and external work needs independent authorization and budget admission.
    /// Claims and results commit together, including work recorded on a retry.
    pub async fn watch_finding_use_signals(&self) {
        loop {
            match self.register_finding_use_signals().await {
                Ok(true) => tokio::task::yield_now().await,
                Ok(false) => tokio::time::sleep(POLL_INTERVAL).await,
                Err(error) => {
                    eprintln!("MemScope could not register Finding memory use: {error}");
                    tokio::time::sleep(Duration::from_secs(2)).await;
                }
            }
        }
    }

    /// Claim available evidence changes and persist at most one witness per Finding revision.
    ///
    /// Either endpoint of a verified recall relation or the Finding itself can
    /// arrive last. Pending changes have their own claim and survive restart.
    async fn register_finding_use_signals(&self) -> Result<bool, sqlx::Error> {
        let mut tx = self.pool.begin().await?;
        let changes: Vec<i64> = sqlx::query_scalar(
            "SELECT id FROM finding_use_changes ORDER BY id LIMIT $1 FOR UPDATE SKIP LOCKED",
        )
        .bind(BATCH_SIZE)
        .fetch_all(&mut *tx)
        .await?;
        if changes.is_empty() {
            return Ok(false);
        }
        sqlx::query(include_str!("register_finding_use_signals.sql"))
            .bind(&changes)
            .execute(&mut *tx)
            .await?;
        sqlx::query("DELETE FROM finding_use_changes WHERE id = ANY($1)")
            .bind(&changes)
            .execute(&mut *tx)
            .await?;
        tx.commit().await?;
        Ok(true)
    }
}
