//! Admission and authorized reads for independently established problems.

mod guard;
mod list;
mod memory_use;
mod progress;

pub use guard::MemoryProtection;

use memscope_protocol::check::{CheckOutcome, CheckResult, TransitionEvidence};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::{
    Finding, FindingDetail, FindingEvidence, FindingExplanation, FindingInbox, FindingInboxEntry,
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
/// A completed task revision with no new proposal retains the preceding
/// review rejection without reading its private feedback.
pub(crate) const FINDING_QUERY: &str = "
    SELECT f.finding_id, f.revision, f.result, f.current, b.subject_kind,
        CASE WHEN state.position IS NOT NULL THEN jsonb_strip_nulls(jsonb_build_object(
            'notice', jsonb_build_object('source_id', state.notice_source, 'event_id', state.notice_event),
            'original_notice', CASE WHEN original.position IS NOT NULL THEN
                 jsonb_build_object('source_id', original.notice_source, 'event_id', original.notice_event)
            END,
            'replacement_version_id', replacement.observed_version_id
        )) || jsonb_build_object('prior_version_id', state.previous_version_id) END AS transition,
        EXISTS (
            SELECT 1 FROM finding_experiments e
            WHERE e.finding_revision = f.revision AND e.withdrawn_at IS NULL
        ) AS has_comparison,
        i.finding_revision IS NOT NULL AS prepared,
        i.interrupted_at IS NOT NULL AS interrupted,
        p.finding_revision IS NOT NULL AS proposed,
        (p.proposal ->> 'replacement' IS NOT NULL
            OR COALESCE(jsonb_array_length(p.proposal->'related_edits'), 0)>0) AS has_edit,
        analyst.outcome AS analyst_outcome, analyst.abstention AS analyst_abstention,
        reviewer.outcome AS review_outcome,
        verification.outcome AS verification_outcome,
        (trial.criteria_digest IS NOT NULL OR COALESCE(p.round = 3, false)
            AND p.proposal ->> 'replacement' IS NOT NULL
            AND COALESCE(jsonb_array_length(p.proposal->'related_edits'),0)=0) AS reviewed,
        attempt.experiment_id IS NOT NULL AS admitted, trial.rejected, attempt.stops AS stopped,
        prior_review.rejected AS revision_rejection,
        CASE WHEN a.proof #>> '{verification,publication,reason}' IS NOT NULL AND CASE
            WHEN b.registered_check = 'state_transition' THEN EXISTS (
                SELECT FROM reviewable_state_change_at(r.source_id, r.event_id, a.through, r.basis_position)
            ) ELSE EXISTS (
                SELECT FROM reviewable_write_sources provenance
                WHERE provenance.source_id = r.source_id AND provenance.write_event_id = r.event_id
                  AND provenance.extraction_position <= a.through AND provenance.write_position <= a.through
            ) END THEN
                CASE WHEN jsonb_array_length(a.proof #> '{verification,publication,concerns}') > 0
                    THEN concat(jsonb_array_length(a.proof #> '{verification,publication,concerns}') + 1,
                                ' concerns · ', a.proof #>> '{verification,publication,reason}')
                    ELSE a.proof #>> '{verification,publication,reason}'
                END
            END AS summary
    FROM public_finding_revisions f
    JOIN check_registrations r ON r.registration_id = f.finding_id
    JOIN check_attempts a ON a.attempt_id = f.result ->> 'check_id'
    JOIN check_bindings b ON b.approval_id = r.approval_id
    LEFT JOIN LATERAL state_change_at(r.source_id, r.event_id, a.through, r.basis_position) state
       ON b.registered_check = 'state_transition'
    LEFT JOIN LATERAL state_change_at(r.source_id, r.event_id, a.through) original
       ON r.basis_position IS NOT NULL
    LEFT JOIN journal_events replacement ON replacement.position = r.basis_position
       AND replacement.source_id = r.source_id
    LEFT JOIN finding_investigations i ON i.finding_revision = f.revision AND f.current
    LEFT JOIN LATERAL (
        SELECT round, outcome, abstention FROM finding_turns WHERE identity = i.finding_revision::text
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
    LEFT JOIN finding_task_reviews prior_review ON prior_review.finding_revision = i.finding_revision
        AND prior_review.round = 1 AND prior_review.feedback IS NOT NULL
        AND analyst.round = 2 AND analyst.outcome = 'completed' AND p.round IS NULL
    LEFT JOIN finding_turns reviewer ON reviewer.identity = i.finding_revision::text
        AND reviewer.purpose = 'probe_review' AND reviewer.round = p.round
        AND reviewer.dispatched_at IS NOT NULL
    LEFT JOIN LATERAL (
        SELECT experiment_id, stops FROM finding_experiment_attempts
        WHERE finding_revision = p.finding_revision AND round = p.round
        ORDER BY execution DESC LIMIT 1
    ) attempt ON TRUE
    LEFT JOIN LATERAL (
        SELECT outcome FROM finding_turns WHERE identity = attempt.experiment_id::text
            AND purpose = 'verification' AND dispatched_at IS NOT NULL
        ORDER BY round DESC LIMIT 1
    ) verification ON TRUE";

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
    #[sqlx(json(nullable))]
    transition: Option<TransitionEvidence>,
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

/// One public finding and its currently readable supporting evidence.
pub(crate) struct ReviewedFinding {
    /// Immutable public Finding selected by the caller.
    pub(crate) finding: Finding,
    /// Whether the original approval still applies.
    pub(crate) current: bool,
    /// Approved record and notice for a qualified state transition.
    pub(crate) transition: Option<TransitionEvidence>,
    /// Later creation that qualified the selected earlier record.
    pub(crate) basis_position: Option<i64>,
    /// Source-fidelity explanation verified against retained original evidence.
    pub(crate) review: Option<ReviewEvidence>,
    /// Approved explanation anchored to the reviewed native change and notice.
    transition_explanation: Option<FindingExplanation>,
}

impl ReviewedFinding {
    /// The currently readable, independently published result and excerpts.
    pub(crate) fn explanation(&self) -> Option<&FindingExplanation> {
        self.transition_explanation
            .as_ref()
            .or_else(|| self.review.as_ref().map(|review| &review.explanation))
    }

    /// Use the same verified publication for Workbench and the scoped Analyst.
    pub(crate) fn take_explanation(&mut self) -> Option<FindingExplanation> {
        self.transition_explanation
            .take()
            .or_else(|| self.review.take().map(|review| review.explanation))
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
        self.authorize_read(token)?;
        let revision = parse_revision(revision)?;
        let mut tx = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        let mut detail = Self::finding_at(&mut tx, id, revision).await?;
        let evidence_readable = detail.current
            && (detail.review.is_some()
                || detail.transition.is_some()
                    && Self::transition_text_readable(&mut tx, revision).await?);
        let repair_attempts = Self::repair_attempts(revision, evidence_readable, &mut tx).await?;
        let explanation = detail.take_explanation();
        tx.commit().await?;
        Ok(FindingDetail {
            repair_attempts,
            current: detail.current,
            finding: detail.finding,
            transition: detail.transition,
            explanation,
        })
    }

    /// Retained lineage can outlive its body. Release compared excerpts only
    /// while the notice and all applicable version bodies remain readable.
    async fn transition_text_readable(
        connection: &mut PgConnection,
        revision: i64,
    ) -> Result<bool, Error> {
        Ok(sqlx::query_scalar(
            "SELECT EXISTS (
                SELECT FROM public_finding_revisions f
                JOIN check_registrations r ON r.registration_id=f.finding_id
                JOIN LATERAL state_change_at(r.source_id, r.event_id, (f.result->>'through')::bigint, r.basis_position) e ON true
                LEFT JOIN memory_version_content old ON old.position=e.previous_position
                JOIN memory_version_content new ON new.position=e.position
                WHERE f.revision=$1 AND f.current
                  AND e.notice IS NOT NULL AND new.body IS NOT NULL
                  AND (e.previous_position IS NULL OR old.body IS NOT NULL)
            )",
        )
        .bind(revision)
        .fetch_one(connection)
        .await?)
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
        self.authorize_read(token)?;
        let mut tx = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        let detail = Self::finding_at(&mut tx, id, parse_revision(revision)?).await?;
        let evidence = if let Some(review) = detail.review {
            let time = review
                .source_time(&mut tx, detail.finding.through.get())
                .await?;
            let mut evidence = review.excerpts();
            evidence.source_time = time;
            Some(evidence)
        } else {
            None
        };
        tx.commit().await?;
        Ok(evidence)
    }

    /// Resolve the exact public revision and revalidate its approved text.
    pub(crate) async fn finding_review(
        &self,
        token: &str,
        id: &str,
        revision: &str,
    ) -> Result<ReviewedFinding, Error> {
        self.authorize_read(token)?;
        let revision = parse_revision(revision)?;
        let mut tx = self.pool.begin().await?;
        let detail = Self::finding_at(&mut tx, id, revision).await?;
        tx.commit().await?;
        Ok(detail)
    }

    /// Use the caller's snapshot for Findings and related authorized reads.
    pub(crate) async fn finding_at(
        tx: &mut PgConnection,
        id: &str,
        revision: i64,
    ) -> Result<ReviewedFinding, Error> {
        let mut query = QueryBuilder::new(FINDING_QUERY);
        query
            .push(" WHERE f.finding_id = ")
            .push_bind(id)
            .push(" AND f.revision = ")
            .push_bind(revision);
        let mut row = query
            .build_query_as::<FindingRow>()
            .fetch_optional(&mut *tx)
            .await?
            .ok_or(Error::NotFound)?;
        let current = row.current;
        let transition = row.transition.take();
        let finding = row.finding();
        let (publication, basis_position) = sqlx::query_as::<
            _,
            (Option<Json<FindingExplanation>>, Option<i64>),
        >(
            "SELECT NULLIF(proof #> '{verification,publication}', 'null'::jsonb), r.basis_position
             FROM check_attempts JOIN check_registrations r USING (registration_id)
             WHERE attempt_id = $1",
        )
        .bind(&finding.check_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(Error::NotFound)?;
        let publication = publication.map(|Json(explanation)| explanation);
        let (review, transition_explanation) = if transition.is_some() {
            (
                None,
                finding_explanation::readable_transition(tx, &finding, publication, basis_position)
                    .await?,
            )
        } else {
            (
                finding_explanation::readable(tx, &finding, publication).await?,
                None,
            )
        };
        Ok(ReviewedFinding {
            finding,
            current,
            transition,
            basis_position,
            review,
            transition_explanation,
        })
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
