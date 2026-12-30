//! Derive the public stage from an exact revision's work. Neither a proposed
//! edit nor an unsuccessful experiment changes the original check outcome.

use memscope_protocol::finding::{InvestigationProgress as Stage, InvestigationStop as Stop};
use sqlx::{FromRow, types::Json};

/// Facts read at the same cut as the authorized inbox or detail query.
#[derive(FromRow)]
pub(super) struct Work {
    prepared: bool,
    proposed: bool,
    has_edit: bool,
    analyst_outcome: Option<String>,
    analyst_abstention: Option<Json<Stop>>,
    review_outcome: Option<String>,
    verification_outcome: Option<String>,
    reviewed: bool,
    admitted: bool,
    rejected: Option<Json<Vec<Stop>>>,
    revision_rejection: Option<Json<Vec<Stop>>>,
    stopped: Option<Json<Vec<Stop>>>,
    interrupted: bool,
}

impl Work {
    /// Prefer retained outcomes to transient activity. Completed work without a
    /// proposal is different from either an interrupted turn or a missing grant.
    pub(super) fn progress(self) -> Option<Stage> {
        if !self.prepared {
            return None;
        }
        if let Some(Json(reasons)) = self.rejected.or(self.stopped) {
            return Some(Stage::Stopped { reasons });
        }
        let analyst = self.analyst_outcome.as_deref();
        let review = self.review_outcome.as_deref();
        let verification = self.verification_outcome.as_deref();
        let interrupted = [analyst, review, verification]
            .into_iter()
            .any(|outcome| matches!(outcome, Some("failed" | "cancelled")));
        Some(if self.interrupted || interrupted {
            Stage::Stopped {
                reasons: vec![Stop::Interrupted],
            }
        } else if verification.is_some() {
            Stage::Evaluating
        } else if self.admitted {
            Stage::Comparing
        } else if self.reviewed {
            Stage::AwaitingComparison
        } else if review.is_some() {
            Stage::ReviewingTasks
        } else if self.has_edit {
            Stage::PatchProposed
        } else if self.proposed {
            Stage::HypothesisReady
        } else if let Some(Json(mut reasons)) = self.revision_rejection {
            // Lead with the independently established reason the task needs revision.
            reasons.push(Stop::NoProposal);
            Stage::Stopped { reasons }
        } else if analyst == Some("completed") {
            let mut reasons = vec![Stop::NoProposal];
            if let Some(Json(abstention)) = self.analyst_abstention {
                reasons.push(abstention);
            }
            Stage::Stopped { reasons }
        } else if analyst.is_some() {
            Stage::Investigating
        } else {
            Stage::Prepared
        })
    }
}
