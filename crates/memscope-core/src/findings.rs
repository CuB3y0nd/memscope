//! Admission and authorized reads for independently established problems.

mod guard;
mod memory_use;
mod progress;

pub use guard::MemoryProtection;

use memscope_protocol::check::{CheckOutcome, CheckResult, review::VerifiedCheck};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::{
    Finding, FindingDetail, FindingEvidence, FindingInbox, FindingInboxEntry,
};
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection, QueryBuilder};

use crate::checks::finding_explanation::{self, ReviewEvidence};
use crate::{Error, Journal};

/// Keep a bounded inbox and fetch one more row to distinguish a complete list.
const INBOX_LIMIT: u16 = 32;

/// Read visible checks, experiment links and the approved reason in one query.
/// The reason was verified at publication. Check whether its immutable inputs
/// still exist without downloading, reconstructing or parsing their bodies.
pub(crate) const FINDING_QUERY: &str = "
    SELECT f.finding_id, f.revision, f.result, f.current, b.subject_kind,
        EXISTS (
            SELECT 1 FROM finding_experiments e
            WHERE e.finding_revision = f.revision AND e.withdrawn_at IS NULL
        ) AS has_comparison,
        i.finding_revision IS NOT NULL AS prepared,
        i.interrupted_at IS NOT NULL AS interrupted,
        p.finding_revision IS NOT NULL AS proposed,
        p.proposal ->> 'replacement' IS NOT NULL AS has_edit,
        analyst.outcome AS analyst_outcome, reviewer.outcome AS review_outcome,
        verification.outcome AS verification_outcome,
        trial.finding_revision IS NOT NULL AS reviewed,
        trial.experiment_id IS NOT NULL AS admitted, trial.rejected, trial.stopped,
        CASE
            WHEN b.subject_kind = 'context_use' THEN COALESCE(
                a.proof #>> '{verification,publication,reason}',
                (
                    SELECT decision ->> 'basis'
                    FROM jsonb_array_elements(a.proof #> '{verification,decisions}') decision
                    WHERE decision ->> 'holds' = 'false'
                    LIMIT 1
                )
            )
            WHEN a.proof #>> '{verification,publication,reason}' IS NOT NULL AND EXISTS (
                SELECT 1 FROM reviewable_write_sources provenance
                WHERE provenance.source_id = r.source_id AND provenance.write_event_id = r.event_id
                  AND provenance.extraction_position <= a.through AND provenance.write_position <= a.through
            ) THEN a.proof #>> '{verification,publication,reason}'
        END AS summary
    FROM public_finding_revisions f
    JOIN check_registrations r ON r.registration_id = f.finding_id
    JOIN check_attempts a ON a.attempt_id = f.result ->> 'check_id'
    JOIN check_bindings b ON b.approval_id = r.approval_id
    LEFT JOIN finding_investigations i ON i.finding_revision = f.revision AND f.current
    LEFT JOIN LATERAL (
        SELECT round, outcome FROM finding_turns WHERE identity = i.finding_revision::text
            AND purpose = 'investigation' AND dispatched_at IS NOT NULL
        ORDER BY round DESC LIMIT 1
    ) analyst ON TRUE
    LEFT JOIN LATERAL (
        SELECT * FROM finding_proposals WHERE finding_revision = i.finding_revision
            AND round >= COALESCE(analyst.round, 1)
        ORDER BY round DESC LIMIT 1
    ) p ON TRUE
    LEFT JOIN finding_task_reviews trial ON trial.finding_revision = p.finding_revision
        AND trial.round = p.round
    LEFT JOIN finding_turns reviewer ON reviewer.identity = i.finding_revision::text
        AND reviewer.purpose = 'probe_review' AND reviewer.round = p.round
        AND reviewer.dispatched_at IS NOT NULL
    LEFT JOIN finding_turns verification ON verification.identity = i.finding_revision::text
        AND verification.purpose = 'verification' AND verification.dispatched_at IS NOT NULL";

/// Admit a public check violation in the same transaction that completes its check.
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
pub(crate) struct FindingRow {
    finding_id: String,
    /// Journal revision used to join the priority projection at the same cut.
    pub(crate) revision: i64,
    result: Json<CheckResult>,
    current: bool,
    subject_kind: String,
    summary: Option<String>,
    has_comparison: bool,
    #[sqlx(flatten)]
    work: progress::Work,
}

impl FindingRow {
    /// Preserve the original check and exact event cut in the domain response.
    fn finding(self) -> Finding {
        let Json(result) = self.result;
        Finding {
            id: self.finding_id,
            revision: self.revision.to_string(),
            check_id: result.check_id,
            check: result.check,
            check_name: result.check_name,
            subject_kind: self.subject_kind,
            has_comparison: self.has_comparison,
            investigation: if self.has_comparison {
                None
            } else {
                self.work.progress()
            },
            subject: result.subject,
            through: result.through,
            checked_at: result.checked_at,
        }
    }

    /// Expose the approved explanation only on the inbox projection.
    pub(crate) fn inbox_entry(mut self) -> FindingInboxEntry {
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
        self.list_findings(token, None).await
    }

    /// Read the current public Findings for one exact observation.
    ///
    /// # Errors
    /// Rejects an invalid read grant or reports a storage failure.
    pub async fn findings_for_subject(
        &self,
        token: &str,
        subject: &EventRef,
    ) -> Result<FindingInbox, Error> {
        self.list_findings(token, Some(subject)).await
    }

    /// Apply the optional exact subject before ordering or limiting results.
    async fn list_findings(
        &self,
        token: &str,
        subject: Option<&EventRef>,
    ) -> Result<FindingInbox, Error> {
        self.authorize_read(token)?;
        let mut query = QueryBuilder::new(FINDING_QUERY);
        query.push(" WHERE f.current");
        if let Some(subject) = subject {
            query
                .push(" AND r.source_id = ")
                .push_bind(&subject.source_id)
                .push(" AND r.event_id = ")
                .push_bind(&subject.event_id);
        }
        query
            .push(" ORDER BY f.revision DESC LIMIT ")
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
        let (finding, current, review) = self.finding_review(token, id, revision).await?;
        Ok(FindingDetail {
            current,
            finding,
            explanation: review.map(|review| review.explanation),
        })
    }

    /// Read the approved excerpts and locate their selection in captured input.
    ///
    /// Uses the same exact revision, current read grant and evidence availability
    /// checks as the bounded Finding detail. Unpublished evidence yields `None`.
    ///
    /// # Errors
    /// Rejects an invalid grant. Malformed, private and unknown revisions return
    /// not found, and Journal read failures are propagated.
    pub async fn finding_evidence(
        &self,
        token: &str,
        id: &str,
        revision: &str,
    ) -> Result<Option<FindingEvidence>, Error> {
        let (_, _, review) = self.finding_review(token, id, revision).await?;
        Ok(review.and_then(ReviewEvidence::excerpts))
    }

    /// Resolve the exact public revision and revalidate its approved text.
    pub(crate) async fn finding_review(
        &self,
        token: &str,
        id: &str,
        revision: &str,
    ) -> Result<(Finding, bool, Option<ReviewEvidence>), Error> {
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
        let publication = sqlx::query_scalar::<_, Option<Json<VerifiedCheck>>>(
            "SELECT NULLIF(proof #> '{verification}', 'null'::jsonb)
             FROM check_attempts WHERE attempt_id = $1",
        )
        .bind(&finding.check_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(Error::NotFound)?
        .and_then(|Json(review)| {
            if finding.subject_kind == "context_use" {
                finding_explanation::from_review(review)
            } else {
                review.publication
            }
        });
        let review = finding_explanation::readable(&mut tx, &finding, publication).await?;
        tx.commit().await?;
        Ok((finding, current, review))
    }
}

/// Require the exact canonical decimal revision used by Finding lookup.
pub(crate) fn parse_revision(revision: &str) -> Result<i64, Error> {
    revision
        .parse::<i64>()
        .ok()
        .filter(|value| *value > 0 && value.to_string() == revision)
        .ok_or(Error::NotFound)
}
