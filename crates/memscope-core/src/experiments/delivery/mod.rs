//! Reconcile one local restored attempt's reported stream endings with its Journal.

mod reconciliation;
#[cfg(test)]
mod tests;

use std::collections::BTreeMap;

use memscope_protocol::coverage::ProducerSequence;
use memscope_protocol::evidence::JournalPosition;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::journal::CaptureReconciliation;
use crate::journal::decimal_count;

pub(super) use reconciliation::reconcile;

/// Bounded shutdown disposition supplied by the source's actual collector.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
enum DrainOutcome {
    Drained,
    Incomplete,
    TimedOut,
}

/// One claim received from the attempt's collector after the workload stopped.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProducerEnding {
    /// Identity allocated by the collector and recorded on delivered observations.
    producer_id: String,
    /// Final collector epoch to which the last sequence belongs.
    producer_epoch: String,
    /// Highest allocated sequence, or null for a collector with no observations.
    last_allocated_sequence: Option<ProducerSequence>,
    /// The summary excludes earlier epochs; this slice requires one epoch.
    earlier_epochs_omitted: bool,
    /// Allocated observations the collector knows it lost.
    #[serde(with = "decimal_count")]
    known_lost: u64,
    /// Allocated observations without a confirmed receipt after retries.
    #[serde(with = "decimal_count")]
    unconfirmed: u64,
    /// Observations whose delivery had no final disposition.
    #[serde(with = "decimal_count")]
    unsettled: u64,
    /// Result of the collector's bounded shutdown.
    delivery: DrainOutcome,
}

/// A limit in the attempt's report rather than in a specific producer's stream.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CaptureReportIssue {
    /// The expected supervisor frame did not arrive.
    MissingFrame,
    /// The report could not be read or decoded as a bounded frame.
    InvalidFrame,
    /// A claim named a source outside this admitted attempt.
    UnregisteredSource,
}

/// Reports collected by the local Runner, separate from the business response.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttemptCompletion {
    /// Source claims. An explicit null identifies a producer without a summary.
    pub reports: BTreeMap<String, Option<ProducerEnding>>,
    /// Transport issue, when the supervisor could not supply the expected frame.
    pub issue: Option<CaptureReportIssue>,
}

impl AttemptCompletion {
    /// Retain exact retry identity without storing unregistered producer claims.
    fn digest(&self) -> Result<String, serde_json::Error> {
        Ok(Sha256::digest(serde_json::to_vec(self)?)
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect())
    }
}

/// Why the ending of a registered source could not be established.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CaptureEndGap {
    /// No completion report was received for this registered source.
    MissingReport,
    /// The producer did not return a final summary.
    UnavailableReport,
    /// The producer did not report a nonempty, settled single epoch.
    IncompleteReport,
    /// The Journal cannot associate the claimed stream uniquely with this attempt.
    StreamMismatch,
    /// Committed observations and gap reports disagree with the producer's claim.
    SequenceGap,
    /// At least one declared attachment did not arrive complete and verified.
    IncompleteContent,
}

/// Ending evidence for one expected source, with the actual claim and Journal accounting.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct SourceEnding {
    /// Registered Backend Adapter or Execution Hook identity for this attempt.
    pub source_id: String,
    /// The retained producer claim, if the Runner received it.
    pub report: Option<ProducerEnding>,
    /// The Journal's sequence comparison when the stream could be read.
    pub reconciliation: Option<CaptureReconciliation>,
    /// Reasons this source cannot establish a complete delivery at the cut.
    pub gaps: Vec<CaptureEndGap>,
}

/// Ending evidence for both sources of one local finite attempt.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CaptureEnd {
    /// Immutable Journal cut at which both source reports were reconciled.
    pub through: JournalPosition,
    /// Backend Adapter and Execution Hook, in that order.
    pub sources: [SourceEnding; 2],
    /// Problems with the entire report envelope or source inventory.
    pub report_issues: Vec<CaptureReportIssue>,
    /// Fingerprint of the exact report supplied by the local Runner.
    claim_sha256: String,
}

impl CaptureEnd {
    /// Both expected producers must finish with reconciled, gap-free evidence.
    pub(super) fn complete(&self) -> bool {
        self.report_issues.is_empty() && self.sources.iter().all(|source| source.gaps.is_empty())
    }

    /// Check that a retry carries the same claim for each registered source.
    pub(super) fn matches_claims(
        &self,
        completion: &AttemptCompletion,
    ) -> Result<bool, serde_json::Error> {
        Ok(self.claim_sha256 == completion.digest()?)
    }
}
