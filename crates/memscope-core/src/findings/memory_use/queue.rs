//! Register verifiable model exposure for an independently reviewed write.

use std::time::Duration;

use sqlx::PgConnection;

use crate::Journal;

/// Bound the number of contexts or recalls expanded from one change.
pub(super) const PAGE_SIZE: u16 = 16;
const POLL_INTERVAL: Duration = Duration::from_millis(500);

/// One durable scan and the observation cut first available to its worker.
#[derive(sqlx::FromRow)]
struct Change {
    id: i64,
    event_position: Option<i64>,
    finding_revision: Option<i64>,
    event_kind: Option<String>,
    after_position: i64,
    through: i64,
}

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

    /// Claim one evidence change and persist at most one witness per Finding revision.
    ///
    /// Either endpoint of a verified recall relation or the Finding itself can
    /// arrive last. Pending changes have their own claim and survive restart.
    pub(super) async fn register_finding_use_signals(&self) -> Result<bool, sqlx::Error> {
        let mut tx = self.pool.begin().await?;
        let change = sqlx::query_as::<_, Change>(
            "SELECT c.id, c.event_position, c.finding_revision, c.after_position,
                    COALESCE(c.through, watermark.position) AS through,
                    event.observation #>> '{payload,kind}' AS event_kind
             FROM finding_use_changes c
             CROSS JOIN journal_cursor watermark
             LEFT JOIN journal_events event ON event.position = c.event_position
             ORDER BY c.id LIMIT 1 FOR UPDATE OF c SKIP LOCKED",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let Some(change) = change else {
            return Ok(false);
        };
        let continuation = change.apply(&mut tx).await?;
        sqlx::query("DELETE FROM finding_use_changes WHERE id = $1")
            .bind(change.id)
            .execute(&mut *tx)
            .await?;
        if let Some(after) = continuation {
            sqlx::query(
                "INSERT INTO finding_use_changes (event_position, finding_revision, after_position, through)
                 VALUES ($1, $2, $3, $4)",
            )
            .bind(change.event_position)
            .bind(change.finding_revision)
            .bind(after)
            .bind(change.through)
            .execute(&mut *tx)
            .await?;
        }
        tx.commit().await?;
        Ok(true)
    }
}

impl Change {
    /// Process a direct context, the contexts in a recall's run, or recalls for
    /// a newly published Finding. Remaining pages go to the tail of the queue.
    async fn apply(&self, tx: &mut PgConnection) -> Result<Option<i64>, sqlx::Error> {
        match (
            self.event_kind.as_deref(),
            self.event_position,
            self.finding_revision,
        ) {
            (Some("context_use"), Some(position), None) => {
                self.record(tx, &[position], None).await?;
                Ok(None)
            }
            (Some("retrieval"), Some(position), _) => {
                let contexts = sqlx::query_scalar::<_, i64>(
                    "SELECT context.position FROM journal_events recall
                     JOIN journal_sources execution ON execution.kind = 'execution'
                     JOIN journal_events context ON context.source_id = execution.source_id
                        AND context.run_id = recall.run_id
                        AND context.session_id IS NOT DISTINCT FROM recall.session_id
                     WHERE recall.position = $1 AND context.observation #>> '{payload,kind}' = 'context_use'
                        AND context.position > $2 AND context.position <= $3
                        AND ($4::bigint IS NULL OR NOT EXISTS (
                            SELECT 1 FROM finding_use_signals WHERE finding_revision = $4
                        ))
                     ORDER BY context.position LIMIT $5",
                )
                .bind(position)
                .bind(self.after_position)
                .bind(self.through)
                .bind(self.finding_revision)
                .bind(i64::from(PAGE_SIZE) + 1)
                .fetch_all(&mut *tx)
                .await?;
                let (page, next) = page(&contexts);
                self.record(tx, page, Some(position)).await?;
                Ok(next)
            }
            (None, None, Some(revision)) => {
                let recalls = sqlx::query_scalar::<_, i64>(
                    "SELECT DISTINCT reference.retrieval_position FROM public_finding_revisions f
                     JOIN check_registrations r ON r.registration_id = f.finding_id
                     JOIN verified_recall_versions reference ON reference.source_id = r.source_id
                        AND reference.write_event_id = r.event_id AND reference.write_position <= $3
                     WHERE f.revision = $1 AND f.current
                        AND reference.retrieval_position > $2 AND reference.retrieval_position <= $3
                        AND NOT EXISTS (SELECT 1 FROM finding_use_signals s WHERE s.finding_revision = f.revision)
                     ORDER BY reference.retrieval_position LIMIT $4",
                )
                .bind(revision)
                .bind(self.after_position)
                .bind(self.through)
                .bind(i64::from(PAGE_SIZE) + 1)
                .fetch_all(&mut *tx)
                .await?;
                let (page, next) = page(&recalls);
                sqlx::query(
                    "INSERT INTO finding_use_changes (event_position, finding_revision, through)
                     SELECT unnest($1::bigint[]), $2, $3",
                )
                .bind(page)
                .bind(revision)
                .bind(self.through)
                .execute(&mut *tx)
                .await?;
                Ok(next)
            }
            _ => Ok(None),
        }
    }

    /// Register newly witnessed Findings using only the selected context page.
    async fn record(
        &self,
        tx: &mut PgConnection,
        contexts: &[i64],
        recall: Option<i64>,
    ) -> Result<(), sqlx::Error> {
        if !contexts.is_empty() {
            sqlx::query("SELECT register_finding_use_signals($1, $2, $3, $4)")
                .bind(contexts)
                .bind(recall)
                .bind(self.finding_revision)
                .bind(self.through)
                .execute(tx)
                .await?;
        }
        Ok(())
    }
}

/// Keep a bounded page and continue only when one more entry was observed.
fn page(positions: &[i64]) -> (&[i64], Option<i64>) {
    let limit = usize::from(PAGE_SIZE);
    if let Some((page, _)) = positions.split_at_checked(limit)
        && positions.len() > limit
    {
        (page, page.last().copied())
    } else {
        (positions, None)
    }
}
