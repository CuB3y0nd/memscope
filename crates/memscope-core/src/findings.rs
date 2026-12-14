//! Admission and authorized reads for independently established problems.

use std::time::Duration;

use memscope_protocol::{CheckOutcome, CheckResult, Finding, FindingDetail, FindingInbox};
use sqlx::postgres::PgListener;
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection, QueryBuilder};

use crate::{Error, Journal};

/// Keep a bounded inbox and fetch one more row to distinguish a complete list.
const INBOX_LIMIT: u16 = 32;

/// Select only visible checks and public experiment availability in the same read.
const FINDING_QUERY: &str = "
    SELECT f.finding_id, f.revision, f.result, f.current, b.subject_kind,
        EXISTS (
            SELECT 1 FROM finding_experiments e
            WHERE e.finding_revision = f.revision AND e.withdrawn_at IS NULL
        ) AS has_comparison
    FROM public_finding_revisions f
    JOIN check_registrations r ON r.registration_id = f.finding_id
    JOIN rule_bindings b ON b.rule_id = r.rule_id";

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

/// One authorized row with the original result and the related publication state.
#[derive(FromRow)]
struct FindingRow {
    finding_id: String,
    revision: i64,
    result: Json<CheckResult>,
    current: bool,
    subject_kind: String,
    has_comparison: bool,
}

impl FindingRow {
    /// Preserve the original check and exact event cut in the domain response.
    fn finding(self) -> Finding {
        let Json(result) = self.result;
        Finding {
            id: self.finding_id,
            revision: self.revision.to_string(),
            check_id: result.check_id,
            rule: result.rule,
            rule_name: result.rule_name,
            subject_kind: self.subject_kind,
            has_comparison: self.has_comparison,
            subject: result.subject,
            through: result.through,
            checked_at: result.checked_at,
        }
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
        let mut query = QueryBuilder::new(FINDING_QUERY);
        query
            .push(" WHERE f.current ORDER BY f.revision DESC LIMIT ")
            .push_bind(i64::from(INBOX_LIMIT) + 1);
        let mut rows = query
            .build_query_as::<FindingRow>()
            .fetch_all(&self.pool)
            .await?;
        let truncated = rows.len() > usize::from(INBOX_LIMIT);
        rows.truncate(usize::from(INBOX_LIMIT));
        Ok(FindingInbox {
            findings: rows.into_iter().map(FindingRow::finding).collect(),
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
        let mut query = QueryBuilder::new(FINDING_QUERY);
        query
            .push(" WHERE f.finding_id = ")
            .push_bind(id)
            .push(" AND f.revision = ")
            .push_bind(revision);
        let row = query
            .build_query_as::<FindingRow>()
            .fetch_optional(&self.pool)
            .await?
            .ok_or(Error::NotFound)?;
        Ok(FindingDetail {
            current: row.current,
            finding: row.finding(),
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
