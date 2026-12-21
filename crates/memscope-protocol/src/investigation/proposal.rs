//! An unverified explanation, independent of a confirmed Finding and repair authority.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

use super::evidence::Citation;
use crate::evidence::JournalPosition;

/// One falsifiable explanation.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct SubmitHypothesis {
    /// Concise proposed cause of the observed problem.
    pub hypothesis: String,
    /// User request testing the predicted harm.
    pub affected_task: String,
    /// User request testing unaffected behavior.
    pub normal_task: String,
    /// Observable difference expected between the copies, including a control.
    pub prediction: String,
    /// Full proposed memory text, if supported.
    pub replacement: Option<String>,
    /// Distinct citation handles from this investigation.
    pub citations: Vec<u8>,
}

/// Reviewable suggestion with server-resolved origins. It cannot authorize a job.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AnalystProposal {
    /// The launcher's Journal watermark.
    pub through: JournalPosition,
    /// Tentative explanation separate from the independent verdict.
    pub hypothesis: String,
    /// Proposed task to run on both copies after independent review.
    pub affected_task: String,
    /// Distinct proposed task to check for a regression on the same copies.
    pub normal_task: String,
    /// Expected outcome if the hypothesis is correct.
    pub prediction: String,
    /// Plain text proposal for one write. No executable patch or destination.
    pub replacement: Option<String>,
    /// Verified evidence locations consumed by this session.
    pub citations: Vec<Citation>,
}

/// Recording a suggestion never starts an experiment or changes memory.
#[derive(Debug, Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum ProposalReceipt {
    /// A new suggestion was recorded for this revision.
    Recorded,
    /// The exact same submission was previously recorded.
    AlreadyRecorded,
}
