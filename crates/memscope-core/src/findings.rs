//! Admission and authorized reads for independently established problems.

use std::time::Duration;

use memscope_protocol::{CheckOutcome, CheckResult, Finding, FindingDetail, FindingInbox};
use sqlx::PgConnection;
use sqlx::postgres::PgListener;
use sqlx::types::Json;

use crate::{Error, Journal};

/// Keep a bounded inbox and fetch one more row to distinguish a complete list.
const INBOX_LIMIT: u16 = 32;

/// Admit a public rule violation in the same transaction that completes its check.
pub(crate) async fn record(
    tx: &mut PgConnection,
    result: &CheckResult,
    private: bool,
) -> Result<(), sqlx::Error> {
    if !private && result.outcome == CheckOutcome::Violated {
        sqlx::query(
            "INSERT INTO finding_revisions (finding_id, check_id)
             SELECT registration_id, attempt_id FROM check_attempts WHERE attempt_id = $1
             ON CONFLICT (check_id) DO NOTHING",
        )
        .bind(&result.check_id)
        .execute(tx)
        .await?;
    }
    Ok(())
}

/// Decode a Finding's evidence from the same stored check read by its Inspector.
fn finding((id, revision, Json(result)): (String, i64, Json<CheckResult>)) -> Finding {
    Finding {
        id,
        revision: revision.to_string(),
        check_id: result.check_id,
        rule: result.rule,
        rule_name: result.rule_name,
        subject: result.subject,
        through: result.through,
        checked_at: result.checked_at,
    }
}

impl Journal {
    /// Read the latest bounded public violations for the local Target.
    /// A corrected input or revoked binding makes old results historical. The
    /// exact revision remains readable under the same grant as its check.
    ///
    /// # Errors
    /// Rejects an invalid read grant or reports a Journal storage error.
    pub async fn findings(&self, token: &str) -> Result<FindingInbox, Error> {
        self.authorize_read(token)?;
        let mut rows = sqlx::query_as::<_, (String, i64, Json<CheckResult>)>(
            "SELECT finding_id, revision, result FROM public_finding_revisions
             WHERE current ORDER BY revision DESC LIMIT $1",
        )
        .bind(i64::from(INBOX_LIMIT) + 1)
        .fetch_all(&self.pool)
        .await?;
        let truncated = rows.len() > usize::from(INBOX_LIMIT);
        rows.truncate(usize::from(INBOX_LIMIT));
        Ok(FindingInbox {
            findings: rows.into_iter().map(finding).collect(),
            truncated,
        })
    }

    /// Read one exact public Finding revision without resolving to a newer result.
    ///
    /// # Errors
    /// Rejects an invalid grant. Unknown, malformed, or private references have
    /// the same not-found response.
    pub async fn finding(
        &self,
        token: &str,
        id: &str,
        revision: &str,
    ) -> Result<FindingDetail, Error> {
        self.authorize_read(token)?;
        let revision = revision
            .parse::<i64>()
            .ok()
            .filter(|value| *value > 0 && value.to_string() == revision)
            .ok_or(Error::NotFound)?;
        let (id, revision, check, current) =
            sqlx::query_as::<_, (String, i64, Json<CheckResult>, bool)>(
                "SELECT finding_id, revision, result, current FROM public_finding_revisions
                 WHERE finding_id = $1 AND revision = $2",
            )
            .bind(id)
            .bind(revision)
            .fetch_optional(&self.pool)
            .await?
            .ok_or(Error::NotFound)?;
        Ok(FindingDetail {
            finding: finding((id, revision, check)),
            current,
        })
    }

    /// Wake a trusted local subscriber after committed public Finding changes.
    /// Subscriptions carry no evidence and a reconnect forces a fresh authorized read.
    /// Dropping the future stops the subscription.
    pub async fn watch_findings(&self, changed: impl Fn()) {
        loop {
            if let Ok(mut listener) = PgListener::connect_with(&self.pool).await
                && listener.listen("memscope_findings_changed").await.is_ok()
            {
                changed();
                while listener.try_recv().await.is_ok() {
                    changed();
                }
            }
            tokio::time::sleep(Duration::from_secs(2)).await;
        }
    }
}
