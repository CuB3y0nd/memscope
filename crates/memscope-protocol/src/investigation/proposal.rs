//! An unverified explanation, independent of a confirmed Finding and repair authority.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

use super::evidence::Citation;
use crate::evidence::JournalPosition;

/// Submit one falsifiable explanation. Only issued passage handles can be cited.
#[derive(Debug, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct SubmitHypothesis {
    /// Concise proposed cause of the observed problem.
    pub hypothesis: String,
    /// Exact controlled comparison that could disprove the explanation.
    pub test: String,
    /// Observable difference expected between the copies, including a control.
    pub prediction: String,
    /// Optional suggested text. Requires both complete source and stored memory.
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
    /// Suggested experiment, expressed as data for the operator.
    pub test: String,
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
