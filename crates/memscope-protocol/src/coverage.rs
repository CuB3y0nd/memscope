//! Source-local observation sequence and delivery evidence.

use serde::{Deserialize, Serialize};

/// Position in one producer epoch, assigned before an observation can be lost.
///
/// The canonical decimal string is exact across JavaScript, Python, and Rust.
/// Its maximum is PostgreSQL's signed `bigint` maximum. A sequence cannot
/// establish native operation order, application time, or completeness.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(try_from = "String", into = "String")]
pub struct ProducerSequence(i64);

impl ProducerSequence {
    /// Returns the validated nonnegative integer for range comparisons.
    #[must_use]
    pub fn get(self) -> i64 {
        self.0
    }
}

impl TryFrom<String> for ProducerSequence {
    type Error = &'static str;

    fn try_from(value: String) -> Result<Self, Self::Error> {
        let number: i64 = value
            .parse()
            .map_err(|_| "expected a nonnegative bigint string")?;
        if number < 0 || number.to_string() != value {
            return Err("expected a canonical nonnegative decimal string");
        }
        Ok(Self(number))
    }
}

impl From<ProducerSequence> for String {
    fn from(sequence: ProducerSequence) -> Self {
        sequence.0.to_string()
    }
}

/// A producer's report about an inclusive range of attempted observations.
///
/// Core takes the source from the ingest credential. A report is metadata
/// about delivery, with no captured body or authority to establish task scope.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CaptureGap {
    /// Stable identity for idempotent delivery of this report.
    pub gap_id: String,
    /// Identity of the producing collector.
    pub producer_id: String,
    /// Fresh epoch for this collector stream.
    pub producer_epoch: String,
    /// First affected sequence, inclusive.
    pub first_sequence: ProducerSequence,
    /// Last affected sequence, inclusive.
    pub last_sequence: ProducerSequence,
    /// What the producer knows about the loss or delivery attempt.
    pub reason: CaptureGapReason,
    /// Session reported by the producer, if known.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub session_id: Option<String>,
    /// Task reported by the producer, if known.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub run_id: Option<String>,
}

/// How a producer accounts for the reported sequences.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CaptureGapReason {
    /// Evidence creation failed at an attempted capture boundary.
    CaptureFailed,
    /// The producer had insufficient queue space for the observation.
    QueueFull,
    /// A delivery attempt ended without a verified receipt. It may have committed.
    AcknowledgementUnconfirmed,
}

/// A coverage query for a source, optionally limited to an exact stream range.
#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CaptureCoverageQuery {
    /// Journal cut, defaulting to the current committed position.
    pub through: Option<String>,
    /// Collector identity, required with all of the other range fields.
    pub producer_id: Option<String>,
    /// Collector epoch, required for a sequence range to have meaning.
    pub producer_epoch: Option<String>,
    /// First requested sequence, inclusive.
    pub first_sequence: Option<ProducerSequence>,
    /// Last requested sequence, inclusive.
    pub last_sequence: Option<ProducerSequence>,
}

/// Observation coverage supported by the available producer reports.
#[derive(Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CaptureCoverageStatus {
    /// At least one definite loss intersects the selected scope.
    Partial,
    /// No definite loss is reported. No finite end is proven.
    Unknown,
}

/// A bounded view of delivery evidence for one authorized source.
#[derive(Serialize)]
pub struct CaptureCoverage {
    /// Registered source that reported this evidence.
    pub source_id: String,
    /// Committed position used by the entire query.
    pub through: String,
    /// Strength of the coverage claim, including reports beyond the detail limit.
    pub status: CaptureCoverageStatus,
    /// Most recently committed reports intersecting the requested scope.
    pub gaps: Vec<RecordedCaptureGap>,
    /// More reports intersect the same scope than are shown here.
    pub truncated: bool,
}

/// A producer report and the cut at which the Journal first knew about it.
#[derive(Serialize)]
pub struct RecordedCaptureGap {
    /// Journal position of the report, separate from observation positions.
    pub position: String,
    /// Original claims of the authorized producer.
    pub report: CaptureGap,
}

/// Producer reports attributable to both the task and its recorded session.
///
/// Both sources are examined at the same Journal cut as the task evidence.
/// An open source with no attributable definite report has unknown coverage.
#[derive(Serialize)]
pub struct RunCaptureCoverage {
    /// Inclusive Journal cut for the task evidence and both sources.
    pub through: String,
    /// Coverage from the Backend Adapter and Execution Hook, in that order.
    pub sources: [RunSourceCoverage; 2],
}

/// The reported coverage of an individual source for one task.
#[derive(Serialize)]
pub struct RunSourceCoverage {
    /// Registered source that submitted the matching reports.
    pub source_id: String,
    /// Whether any attributable report establishes a definite loss at the cut.
    pub status: CaptureCoverageStatus,
    /// The latest matching reports, bounded independently of the status.
    pub gaps: Vec<RecordedRunGap>,
    /// Additional matching reports were omitted from the detail list.
    pub truncated: bool,
}

/// A matching report and its position, scoped by the parent task read.
#[derive(Serialize)]
pub struct RecordedRunGap {
    /// Journal position at which the report became part of the evidence.
    pub position: String,
    /// Original identity, stream and affected range of the report.
    pub report: RunGapReport,
}

/// A gap report without the task and session already bound by the parent read.
#[derive(Serialize)]
pub struct RunGapReport {
    /// Original producer-generated report identity.
    pub gap_id: String,
    /// Collector that attempted the observation.
    pub producer_id: String,
    /// Epoch in which the affected sequence was allocated.
    pub producer_epoch: String,
    /// First affected sequence, inclusive.
    pub first_sequence: ProducerSequence,
    /// Last affected sequence, inclusive.
    pub last_sequence: ProducerSequence,
    /// Whether the producer confirmed loss or could not confirm delivery.
    pub reason: CaptureGapReason,
}

impl From<CaptureGap> for RunGapReport {
    /// Preserve the report identity, stream, and range for an already matched task.
    fn from(report: CaptureGap) -> Self {
        Self {
            gap_id: report.gap_id,
            producer_id: report.producer_id,
            producer_epoch: report.producer_epoch,
            first_sequence: report.first_sequence,
            last_sequence: report.last_sequence,
            reason: report.reason,
        }
    }
}
