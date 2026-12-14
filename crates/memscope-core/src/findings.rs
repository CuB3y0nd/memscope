//! Admission and authorized reads for independently established problems.

use memscope_protocol::{CheckOutcome, CheckResult, Finding, FindingInbox};
use sqlx::PgConnection;
use sqlx::types::Json;

use crate::{Error, Journal};

/// Keep a bounded inbox and fetch one more row to distinguish a complete list.
const INBOX_LIMIT: u16 = 32;

/// Admit a public rule violation in the same transaction that completes its check.
/// The caller holds the approved rule lock. This serializes revision assignment
/// for the rule and subject, including concurrent independent reviews.
pub(crate) async fn record(
    tx: &mut PgConnection,
    result: &CheckResult,
    private: bool,
) -> Result<(), sqlx::Error> {
    if !private && result.outcome == CheckOutcome::Violated {
        sqlx::query(
            "INSERT INTO finding_revisions (finding_id, revision, check_id)
             SELECT a.registration_id, COALESCE((
                 SELECT max(f.revision) FROM finding_revisions f
                 WHERE f.finding_id = a.registration_id
             ), 0) + 1, a.attempt_id
             FROM check_attempts a WHERE a.attempt_id = $1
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
            "SELECT f.finding_id, f.revision, a.result
             FROM finding_revisions f JOIN check_attempts a ON a.attempt_id = f.check_id
             JOIN check_registrations r USING (registration_id)
             JOIN rule_bindings b USING (rule_id)
             WHERE NOT b.private AND b.revoked_at IS NULL
               AND COALESCE(a.input_revision, 0) = COALESCE((
                 SELECT i.revision FROM rule_inputs i
                 WHERE i.rule_id = r.rule_id AND i.source_id = r.source_id
                   AND i.event_id = r.event_id
                 ORDER BY i.revision DESC LIMIT 1
               ), 0)
             ORDER BY f.position DESC LIMIT $1",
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
    pub async fn finding(&self, token: &str, id: &str, revision: &str) -> Result<Finding, Error> {
        self.authorize_read(token)?;
        let revision = revision
            .parse::<i64>()
            .ok()
            .filter(|value| *value > 0 && value.to_string() == revision)
            .ok_or(Error::NotFound)?;
        let row = sqlx::query_as::<_, (String, i64, Json<CheckResult>)>(
            "SELECT f.finding_id, f.revision, a.result
             FROM finding_revisions f JOIN check_attempts a ON a.attempt_id = f.check_id
             JOIN check_registrations r USING (registration_id)
             JOIN rule_bindings b USING (rule_id)
             WHERE f.finding_id = $1 AND f.revision = $2 AND NOT b.private",
        )
        .bind(id)
        .bind(revision)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)?;
        Ok(finding(row))
    }
}
