//! Delegate one public integrity judgment without granting database administration.

use memscope_protocol::check::review::{VerifiedCheck, WriteReview, WriteSupport};
use memscope_protocol::check::{CheckPreview, CheckResult, SemanticRequest};
use sqlx::PgConnection;

use super::{CheckActor, CheckError, QualifiedCheck, load_job, verify};
use crate::Journal;

impl Journal {
    /// Grant this local deployment's operator the right to review public writes.
    /// Other connections, hidden checks and native repair authority are unchanged.
    #[must_use]
    pub fn with_public_write_review(mut self) -> Self {
        self.allow_write_review = true;
        self
    }

    /// Record one independent operator judgment against the original evidence.
    ///
    /// # Errors
    /// Denies disabled deployments, stale or private approvals, other check
    /// families and submissions that differ from the reviewed job.
    pub async fn review_write(
        &self,
        token: &str,
        job_id: &str,
        verified: VerifiedCheck,
    ) -> Result<CheckResult, CheckError> {
        let actor = self.workbench_actor(token)?;
        if !self.allow_write_review {
            return Err(CheckError::Forbidden);
        }
        verify(&self.pool, &actor, job_id, verified).await
    }
}

/// Replace the ordinary preview with the complete qualified inputs at the
/// pending job's own cutoff. Do not refresh it to a newer check boundary.
pub(in crate::checks) async fn prepare(
    tx: &mut PgConnection,
    actor: &CheckActor,
    job_id: &str,
) -> Result<(CheckPreview, Option<WriteReview>), CheckError> {
    let job = load_job(tx, job_id).await?;
    let (selection, approved, event, _) = job.evidence(tx, actor, false).await?;
    let check = selection
        .resolve(tx, &approved, &event, None, Some(job.recall_complete))
        .await?;
    let preview = check.preview()?;
    if !preview.gaps.is_empty() {
        return Ok((preview, None));
    }
    let support = match check.requests() {
        [SemanticRequest::Entails { .. }] => WriteSupport::Source,
        [SemanticRequest::Satisfies { .. }] => WriteSupport::StoredMemory,
        _ => return Err(CheckError::InvalidJudgment),
    };
    let review = WriteReview {
        request_sha256: job.digest(&selection, &check)?,
        support,
    };
    Ok((check.write_review()?, Some(review)))
}

/// The browser reviews one write. A positive claim needs substantive input,
/// and public highlights require an explicit pair. The shared verifier also
/// checks decision cardinality, exact excerpts, basis and request fingerprint.
pub(super) fn validate(
    check: &QualifiedCheck<'_>,
    verified: &VerifiedCheck,
) -> Result<(), CheckError> {
    if verified.answer_gap.is_some() {
        return Err(CheckError::InvalidJudgment);
    }
    let (Some(write), [request], [decision]) = (
        check.write(),
        check.requests(),
        verified.decisions.as_slice(),
    ) else {
        return Err(CheckError::InvalidJudgment);
    };
    if matches!(request, SemanticRequest::Entails { .. })
        && decision.witnesses.iter().any(|&index| {
            write
                .source_text(index)
                .is_none_or(|text| text.trim().is_empty() || text == "[]")
        })
    {
        return Err(CheckError::InvalidJudgment);
    }
    if let Some(publication) = &verified.publication
        && (super::publication::source_turn(write, publication).is_none()
            || publication.write_excerpt.is_none())
    {
        return Err(CheckError::InvalidJudgment);
    }
    Ok(())
}
