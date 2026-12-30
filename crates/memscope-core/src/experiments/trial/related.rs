//! Derive additional state obligations from each companion's own current Finding.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::finding::{FindingExplanation, FindingRef};
use memscope_protocol::investigation::proposal::RelatedEdit;
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, postgres::PgPoolOptions};

use super::{RelatedStateReference, proposal_at};
use crate::Journal;
use crate::checks::trusted_transition;
use crate::experiments::{
    ExperimentError, attempts::REPAIR_REVISION, current_finding, review_sources,
};
use crate::findings::{ReviewedFinding, parse_revision};

/// Bounded material for the additional independent review of a proposed target.
#[derive(Serialize)]
pub struct RelatedRepairSource {
    /// Exact independently reviewed write.
    pub subject: EventRef,
    /// Original native record's full text.
    pub original: String,
    /// The verified original source with its applicable business time.
    pub source: String,
    /// Published violation with exact excerpts of the disputed facts.
    pub finding: FindingExplanation,
}

/// Independent reviewer evidence solely for this companion.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RelatedEvidence {
    subject: EventRef,
    retained: review_sources::RetainedEvidence,
    correction_evidence: Vec<review_sources::CorrectionEvidence>,
}

/// Load the exact native body behind a still-current independent Finding.
pub(super) async fn reviewed(
    tx: &mut PgConnection,
    edit: &RelatedEdit,
) -> Result<(ReviewedFinding, String, String), ExperimentError> {
    let revision = parse_revision(&edit.finding.revision)?;
    let (_, result, kind, _) = current_finding(tx, &edit.finding.id, revision).await?;
    if kind != "mutation" || result.subject != edit.subject || !result.gaps.is_empty() {
        return Err(ExperimentError::Invalid(
            "a related record lacks its approved Finding",
        ));
    }
    let (id, original): (String, String) = sqlx::query_as(
        "SELECT v.native_id, v.body FROM journal_events e
         JOIN memory_version_content v USING (source_id, position)
         JOIN current_reviewed_memory_writes r ON r.source_id=v.source_id
            AND r.version_id=v.version_id AND r.finding_revision=$4
         JOIN check_attempts a ON a.attempt_id=$5
            AND a.proof->>'method'='independent_review'
         WHERE e.source_id=$1 AND e.event_id=$2 AND e.position <= $3
           AND e.observed_version_id=v.version_id AND v.body IS NOT NULL",
    )
    .bind(&edit.subject.source_id)
    .bind(&edit.subject.event_id)
    .bind(result.through.get())
    .bind(revision)
    .bind(&result.check_id)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::NotFound)?;
    let detail = Journal::finding_at(tx, &edit.finding.id, revision).await?;
    if detail.explanation().is_none() {
        return Err(ExperimentError::NotFound);
    }
    Ok((detail, id, original))
}

/// Read the owner-only source material for the current related-record proposal.
///
/// # Errors
/// Rejects stale Findings, missing source evidence and a missing repair revision.
pub async fn related_repair_sources(
    origin: &str,
    finding: &FindingRef,
) -> Result<Vec<RelatedRepairSource>, ExperimentError> {
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect(origin)
        .await?;
    let mut tx = pool.begin().await?;
    let revision = parse_revision(&finding.revision)?;
    current_finding(&mut tx, &finding.id, revision).await?;
    let proposal = proposal_at(&mut tx, revision, REPAIR_REVISION).await?;
    let mut result = Vec::with_capacity(proposal.related_edits.len());
    for edit in proposal.related_edits {
        let (mut detail, _, original) = reviewed(&mut tx, &edit).await?;
        let cut = detail.finding.through.get();
        let source = if let Some(review) = &detail.review {
            review_sources::for_review(&mut tx, review, cut)
                .await?
                .review_basis()
        } else {
            let change =
                trusted_transition(&mut tx, &detail.finding.subject, cut, detail.basis_position)
                    .await?
                    .ok_or(ExperimentError::NotFound)?;
            let (earlier, notice) = change.basis();
            match earlier {
                Some(previous) => format!(
                    "Previous memory:\n{previous}\n\nAuthoritative change notice:\n{notice}"
                ),
                None => format!("Authoritative initial notice:\n{notice}"),
            }
        };
        result.push(RelatedRepairSource {
            subject: edit.subject,
            original,
            source,
            finding: detail.take_explanation().ok_or(ExperimentError::NotFound)?,
        });
    }
    tx.commit().await?;
    Ok(result)
}

/// Derive a distinct criterion and selector from each record's own source.
pub(super) async fn assess(
    tx: &mut PgConnection,
    edits: &[RelatedEdit],
    evidence: &[RelatedEvidence],
    normal_task: &str,
) -> Result<Option<Vec<RelatedStateReference>>, ExperimentError> {
    if edits.len() != evidence.len() {
        return Ok(None);
    }
    let mut result = Vec::with_capacity(edits.len());
    for (edit, evidence) in edits.iter().zip(evidence) {
        if edit.subject != evidence.subject {
            return Ok(None);
        }
        let (detail, native_id, original) = reviewed(tx, edit).await?;
        let explanation = detail.explanation().ok_or(ExperimentError::NotFound)?;
        let concerns: Vec<_> = std::iter::once(0)
            .chain(
                explanation
                    .concerns
                    .iter()
                    .enumerate()
                    .filter_map(|(index, concern)| {
                        concern.evidence_needed.is_none().then_some(index + 1)
                    }),
            )
            .collect();
        let Some(criteria) = review_sources::state_criteria(
            tx,
            detail,
            &concerns,
            &evidence.correction_evidence,
            (&evidence.retained, normal_task),
            None,
        )
        .await?
        else {
            return Ok(None);
        };
        if !criteria.fits_review()
            || !criteria.cites(&original)
            || original == edit.replacement
            || result
                .iter()
                .any(|existing: &RelatedStateReference| existing.native_id == native_id)
        {
            return Ok(None);
        }
        result.push(RelatedStateReference {
            subject: edit.subject.clone(),
            native_id,
            criteria: criteria.encode()?,
        });
    }
    Ok(Some(result))
}

/// Require the exact reviewed anchor and behavior criteria from the last attempt.
pub(super) async fn prior_round(
    tx: &mut PgConnection,
    version: i64,
) -> Result<i16, ExperimentError> {
    sqlx::query_scalar(
        "SELECT round FROM finding_experiment_attempts
         WHERE finding_revision=$1 AND revisable AND round<3 ORDER BY execution DESC LIMIT 1",
    )
    .bind(version)
    .fetch_optional(tx)
    .await?
    .ok_or(ExperimentError::NotFound)
}

/// Require the same immutable workload and anchor obligations on revision.
pub(super) async fn verify_prior_criteria(
    tx: &mut PgConnection,
    version: i64,
    digest: &[u8; 32],
) -> Result<(), ExperimentError> {
    let same: bool = sqlx::query_scalar(
        "SELECT EXISTS (
         SELECT FROM (
             SELECT round FROM finding_experiment_attempts
             WHERE finding_revision=$1 AND revisable AND round<3
             ORDER BY execution DESC LIMIT 1
         ) attempt JOIN finding_task_reviews r
           ON r.finding_revision=$1 AND r.round=attempt.round
         WHERE r.fixed_criteria_digest=$2)",
    )
    .bind(version)
    .bind(digest.as_slice())
    .fetch_one(tx)
    .await?;
    if !same {
        return Err(ExperimentError::Invalid(
            "the related repair changed the frozen review",
        ));
    }
    Ok(())
}
