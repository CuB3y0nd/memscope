//! Admission and authorized reads for independently established problems.

mod memory_use;

use memscope_protocol::{
    CheckOutcome, CheckResult, Finding, FindingDetail, FindingExplanation, FindingInbox,
    FindingInboxEntry,
};
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection, QueryBuilder};

use crate::{Error, Journal};

/// Keep a bounded inbox and fetch one more row to distinguish a complete list.
const INBOX_LIMIT: u16 = 32;

/// Read visible checks, experiment links and the approved reason in one query.
/// The reason was verified at publication. Check whether its immutable inputs
/// still exist without downloading, reconstructing or parsing their bodies.
const FINDING_QUERY: &str = "
    SELECT f.finding_id, f.revision, f.result, f.current, b.subject_kind,
        EXISTS (
            SELECT 1 FROM finding_experiments e
            WHERE e.finding_revision = f.revision AND e.withdrawn_at IS NULL
        ) AS has_comparison,
        CASE WHEN a.proof #>> '{verification,publication,reason}' IS NOT NULL AND EXISTS (
            SELECT 1 FROM journal_events write
            JOIN memory_version_content version USING (source_id, position)
            JOIN journal_events extract ON extract.source_id = write.source_id
                AND extract.event_id = write.observation #>> '{payload,extraction_event_id}'
            LEFT JOIN content_refs request ON request.source_id = extract.source_id
                AND request.event_id = extract.event_id AND request.field = 'model_request'
            LEFT JOIN content_objects captured ON captured.content_id = request.content_id
            WHERE write.source_id = r.source_id AND write.event_id = r.event_id
                AND version.version_id = write.observed_version_id AND version.body IS NOT NULL
                AND (
                    (
                        extract.observation #>> '{payload,inputs,request,status}' = 'available'
                        AND extract.observation #>> '{payload,inputs,request,text}' IS NOT NULL
                    )
                    OR (
                        extract.observation #>> '{payload,inputs,request,status}' = 'not_captured'
                        AND captured.verified AND captured.source_complete
                    )
                )
        ) THEN a.proof #>> '{verification,publication,reason}' END AS summary
    FROM public_finding_revisions f
    JOIN check_registrations r ON r.registration_id = f.finding_id
    JOIN check_attempts a ON a.attempt_id = f.result ->> 'check_id'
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
    summary: Option<String>,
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

    /// Expose the approved explanation only on the inbox projection.
    fn inbox_entry(mut self) -> FindingInboxEntry {
        let summary = self.summary.take();
        FindingInboxEntry {
            finding: self.finding(),
            summary,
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
            findings: rows.into_iter().map(FindingRow::inbox_entry).collect(),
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
        let revision = parse_revision(revision)?;
        let mut query = QueryBuilder::new(FINDING_QUERY);
        query
            .push(" WHERE f.finding_id = ")
            .push_bind(id)
            .push(" AND f.revision = ")
            .push_bind(revision);
        let mut tx = self.pool.begin().await?;
        let row = query
            .build_query_as::<FindingRow>()
            .fetch_optional(&mut *tx)
            .await?
            .ok_or(Error::NotFound)?;
        let current = row.current;
        let finding = row.finding();
        let publication = sqlx::query_scalar::<_, Option<Json<FindingExplanation>>>(
            "SELECT NULLIF(proof #> '{verification,publication}', 'null'::jsonb)
             FROM check_attempts WHERE attempt_id = $1",
        )
        .bind(&finding.check_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(Error::NotFound)?
        .map(|Json(explanation)| explanation);
        let explanation =
            crate::checks::finding_explanation::readable(&mut tx, &finding, publication).await?;
        tx.commit().await?;
        Ok(FindingDetail {
            current,
            finding,
            explanation,
        })
    }
}

/// Require the exact canonical decimal revision used by Finding lookup.
fn parse_revision(revision: &str) -> Result<i64, Error> {
    revision
        .parse::<i64>()
        .ok()
        .filter(|value| *value > 0 && value.to_string() == revision)
        .ok_or(Error::NotFound)
}
