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
