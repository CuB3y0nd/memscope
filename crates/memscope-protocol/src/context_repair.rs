//! Isolated recall experiments and their explicit user decisions.

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::experiment::RepairChoice;
use crate::finding::FindingRef;

/// Native recall settings changed by an isolated context experiment.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecallPolicy {
    /// Number of native memories returned.
    pub top_k: u16,
    /// Maximum recalled memories submitted to the answer model.
    pub limit: u16,
}

/// Lifecycle of one approved or proposed recall experiment.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ContextRepairState {
    /// Waiting for the operator's decision.
    AwaitingDecision,
    /// Approved but not yet claimed by the isolated executor.
    Approved,
    /// The operator rejected this exact experiment.
    Declined,
    /// The isolated executor owns this attempt.
    Running,
    /// The repaired answer is available.
    Complete,
    /// The isolated attempt failed.
    Failed,
}

impl ContextRepairState {
    /// Stable storage spelling for this lifecycle state.
    #[must_use]
    pub fn as_str(self) -> &'static str {
        match self {
            Self::AwaitingDecision => "awaiting_decision",
            Self::Approved => "approved",
            Self::Declined => "declined",
            Self::Running => "running",
            Self::Complete => "complete",
            Self::Failed => "failed",
        }
    }
}

/// Owner-authorized registration for one exact Finding and original task.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContextRepairRegistration {
    /// Exact public Finding whose context failed review.
    pub finding: FindingRef,
    /// Original request correlation, unique within this Finding.
    pub request_id: String,
    /// Original user question, not an Analyst-authored probe.
    pub question: String,
    /// Actual answer produced with the original context.
    pub original_answer: String,
    /// Independently supplied answer expected after the proposed repair.
    pub expected_answer: String,
    /// Actual native recall settings.
    pub original_recall: RecallPolicy,
    /// Isolated recall settings proposed for verification.
    pub repair_recall: RecallPolicy,
}

/// Published experiment and its current execution state.
#[derive(Serialize)]
#[serde(rename_all = "snake_case")]
pub struct ContextRepair {
    /// Unique experiment and one-time approval identity.
    pub experiment_id: Uuid,
    /// Original request correlation.
    pub request_id: String,
    /// Original user question.
    pub question: String,
    /// Actual answer produced with the original context.
    pub original_answer: String,
    /// Independently supplied answer expected after the proposed repair.
    pub expected_answer: String,
    /// Actual native recall settings.
    pub original_recall: RecallPolicy,
    /// Approved isolated recall settings.
    pub repair_recall: RecallPolicy,
    /// Current experiment state.
    pub state: ContextRepairState,
    /// Actual repaired answer after approval.
    pub repaired_answer: Option<String>,
    /// Failure detail suitable for the operator.
    pub detail: Option<String>,
}

/// Bounded experiments attached to one exact Finding.
#[derive(Serialize)]
#[serde(rename_all = "snake_case")]
pub struct ContextRepairList {
    /// Registered recall experiments in original request order.
    pub experiments: Vec<ContextRepair>,
}

/// One browser decision on an exact experiment.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContextRepairDecision {
    /// Exact experiment being decided.
    pub experiment_id: Uuid,
    /// Approve one isolated execution or decline the offer.
    pub decision: RepairChoice,
}
