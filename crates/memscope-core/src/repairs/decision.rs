//! Only an explicitly enabled Workbench may decide on a verified replacement.
//! A grant is never the mutation. The executor locks and checks the target again.

use memscope_protocol::experiment::{ExperimentRef, RepairChoice, RepairDecision};

use crate::experiments::{ExperimentError, current_finding};
use crate::findings::parse_revision;
use crate::{Error, Journal};

impl Journal {
    /// Enable decisions only for publications with a separately enrolled target.
    #[must_use]
    pub fn with_repair_decisions(mut self) -> Self {
        self.allow_repair_decisions = true;
        self
    }

    /// Serialize the first decision with withdrawal, revocation and double clicks.
    /// The caller can neither change the candidate nor extend a grant by retrying.
    ///
    /// # Errors
    /// Denies missing grants, outdated publications and previously decided offers.
    pub async fn decide_repair(
        &self,
        token: &str,
        comparison: &ExperimentRef,
        request: RepairDecision,
    ) -> Result<(), ExperimentError> {
        self.authorize_read(token)?;
        if !self.allow_repair_decisions {
            return Err(Error::Unauthorized.into());
        }
        let revision = parse_revision(&comparison.revision)?;
        let mut tx = self.pool.begin().await?;
        let (finding, finding_revision): (String, i64) = sqlx::query_as(
            "SELECT f.finding_id, f.revision FROM finding_experiments e
             JOIN finding_revisions f ON f.revision = e.finding_revision
             WHERE e.experiment_id = $1 AND e.revision = $2",
        )
        .bind(comparison.id)
        .bind(revision)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(ExperimentError::NotFound)?;
        current_finding(&mut tx, &finding, finding_revision).await?;
        sqlx::query(
            "SELECT 1 FROM repair_candidates c
             JOIN finding_experiments e ON e.revision = c.comparison_revision
             JOIN repair_targets t USING (comparison_revision)
             WHERE e.revision = $1 AND t.target_id = $2 AND e.withdrawn_at IS NULL
               AND t.native_scope = c.native_scope AND t.baseline_sha256 = c.baseline_sha256
               AND t.declined_at IS NULL AND e.report ? 'recovery'
             FOR SHARE OF e FOR UPDATE OF t",
        )
        .bind(revision)
        .bind(request.target_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(ExperimentError::Conflict)?;

        // Check the approval in a fresh snapshot after acquiring the target lock.
        let query = match request.decision {
            RepairChoice::Approve => {
                "INSERT INTO repair_approvals
                (comparison_revision, target_id, expires_at_seconds)
                VALUES ($1, $2, floor(extract(epoch FROM clock_timestamp()))::bigint + 600)
                ON CONFLICT DO NOTHING"
            }
            RepairChoice::Decline => {
                "UPDATE repair_targets SET declined_at = clock_timestamp()
                WHERE comparison_revision = $1 AND target_id = $2 AND NOT EXISTS (
                    SELECT 1 FROM repair_approvals WHERE comparison_revision = $1
                )"
            }
        };
        if sqlx::query(query)
            .bind(revision)
            .bind(request.target_id)
            .execute(&mut *tx)
            .await?
            .rows_affected()
            != 1
        {
            return Err(ExperimentError::Conflict);
        }
        tx.commit().await?;
        Ok(())
    }
}
