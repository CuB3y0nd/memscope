//! Source-local delivery reports and coverage at a fixed Journal cut.

use memscope_protocol::{CaptureGap, CaptureGapReason, Observation, ProducerSequence};
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, types::Json};

use crate::{Error, Journal, valid_event_id};

/// Maximum stored reports per batch and returned reports per read.
pub(crate) const MAX_GAPS: u8 = 32;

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

/// Check a canonical randomly generated identifier for a producer or report.
pub(crate) fn valid_stream_id(value: &str) -> bool {
    uuid::Uuid::parse_str(value).is_ok_and(|id| {
        id.get_version_num() == 4
            && id.get_variant() == uuid::Variant::RFC4122
            && id.to_string() == value
    })
}

/// Validate a gap independently of any task bindings or committed events.
pub(crate) fn valid_report(report: &CaptureGap) -> bool {
    valid_stream_id(&report.gap_id)
        && valid_stream_id(&report.producer_id)
        && valid_stream_id(&report.producer_epoch)
        && report.first_sequence.get() <= report.last_sequence.get()
        && report.session_id.as_ref().is_none_or(|session| {
            !session.is_empty() && session.len() <= 128 && !session.contains('\0')
        })
        && report.run_id.as_deref().is_none_or(valid_event_id)
}

/// Reject an observation that reuses a sequence already reported as lost.
pub(crate) async fn check_observation(
    connection: &mut PgConnection,
    source: &str,
    observation: &Observation,
) -> Result<(), Error> {
    let Some(sequence) = observation.sequence else {
        return Ok(());
    };
    let lost: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM journal_capture_gaps
          WHERE source_id = $1 AND producer_id = $2 AND producer_epoch = $3
            AND definite AND first_sequence <= $4 AND last_sequence >= $4)",
    )
    .bind(source)
    .bind(&observation.producer_id)
    .bind(&observation.producer_epoch)
    .bind(sequence.get())
    .fetch_one(connection)
    .await?;
    if lost { Err(Error::Conflict) } else { Ok(()) }
}

/// Store one report idempotently inside the locked observation transaction.
///
/// Definite reports cannot contradict an observed sequence. An unconfirmed
/// acknowledgement can coexist with a committed observation at that sequence.
pub(crate) async fn append_report(
    connection: &mut PgConnection,
    source: &str,
    report: CaptureGap,
    position: &mut i64,
) -> Result<(), Error> {
    let previous: Option<bool> = sqlx::query_scalar(
        "SELECT report = $3 FROM journal_capture_gaps WHERE source_id = $1 AND gap_id = $2",
    )
    .bind(source)
    .bind(&report.gap_id)
    .bind(Json(&report))
    .fetch_optional(&mut *connection)
    .await?;
    match previous {
        Some(true) => return Ok(()),
        Some(false) => return Err(Error::Conflict),
        None => {}
    }
    if report.reason != CaptureGapReason::AcknowledgementUnconfirmed {
        let recorded: bool = sqlx::query_scalar(
            "SELECT EXISTS(SELECT 1 FROM journal_events
              WHERE source_id = $1 AND producer_id = $2 AND producer_epoch = $3
                AND producer_sequence BETWEEN $4 AND $5)",
        )
        .bind(source)
        .bind(&report.producer_id)
        .bind(&report.producer_epoch)
        .bind(report.first_sequence.get())
        .bind(report.last_sequence.get())
        .fetch_one(&mut *connection)
        .await?;
        if recorded {
            return Err(Error::Conflict);
        }
    }
    *position += 1;
    sqlx::query(
        "INSERT INTO journal_capture_gaps (position, source_id, gap_id, report) VALUES ($1, $2, $3, $4)",
    )
    .bind(*position)
    .bind(source)
    .bind(&report.gap_id)
    .bind(Json(&report))
    .execute(connection)
    .await?;
    Ok(())
}

impl Journal {
    /// Read a bounded coverage summary at one committed cut of the Journal.
    ///
    /// This proof is limited to producer reports for the selected source and
    /// range. An active stream has no proven final sequence, including after failures.
    ///
    /// # Errors
    /// Rejects unauthorized reads, unavailable sources, and invalid cuts or ranges.
    pub async fn capture_coverage(
        &self,
        token: &str,
        source: &str,
        query: CaptureCoverageQuery,
    ) -> Result<CaptureCoverage, Error> {
        self.authorize_read(token)?;
        let range = match (
            query.producer_id.as_deref(),
            query.producer_epoch.as_deref(),
            query.first_sequence,
            query.last_sequence,
        ) {
            (None, None, None, None) => (None, None, None, None),
            (Some(producer), Some(epoch), Some(first), Some(last))
                if valid_stream_id(producer)
                    && valid_stream_id(epoch)
                    && first.get() <= last.get() =>
            {
                (
                    Some(producer),
                    Some(epoch),
                    Some(first.get()),
                    Some(last.get()),
                )
            }
            _ => return Err(Error::InvalidPageQuery),
        };
        let current: Option<i64> = sqlx::query_scalar(
            "SELECT position FROM journal_cursor
              WHERE EXISTS(SELECT 1 FROM journal_sources WHERE source_id = $1)",
        )
        .bind(source)
        .fetch_optional(&self.pool)
        .await?;
        let current = current.ok_or(Error::NotFound)?;
        let through = match query.through {
            Some(value) => ProducerSequence::try_from(value)
                .map(ProducerSequence::get)
                .ok()
                .filter(|value| *value <= current)
                .ok_or(Error::InvalidPageQuery)?,
            None => current,
        };
        // Committed records are immutable. Using the same cut makes both reads
        // consistent even when newer producer batches commit between them.
        let details: Vec<(i64, Json<CaptureGap>)> = sqlx::query_as(
            "SELECT position, report FROM journal_capture_gaps
             WHERE source_id = $1 AND position <= $2
               AND ($3::text IS NULL OR (producer_id = $3 AND producer_epoch = $4
                 AND last_sequence >= $5 AND first_sequence <= $6))
             ORDER BY position DESC LIMIT $7",
        )
        .bind(source)
        .bind(through)
        .bind(range.0)
        .bind(range.1)
        .bind(range.2)
        .bind(range.3)
        .bind(i64::from(MAX_GAPS) + 1)
        .fetch_all(&self.pool)
        .await?;
        let truncated = details.len() > usize::from(MAX_GAPS);
        let mut definite = details
            .iter()
            .any(|(_, report)| report.reason != CaptureGapReason::AcknowledgementUnconfirmed);
        if truncated && !definite {
            definite = sqlx::query_scalar(
                "SELECT EXISTS(SELECT 1 FROM journal_capture_gaps
                 WHERE source_id = $1 AND position <= $2 AND definite
                   AND ($3::text IS NULL OR (producer_id = $3 AND producer_epoch = $4
                     AND last_sequence >= $5 AND first_sequence <= $6)))",
            )
            .bind(source)
            .bind(through)
            .bind(range.0)
            .bind(range.1)
            .bind(range.2)
            .bind(range.3)
            .fetch_one(&self.pool)
            .await?;
        }
        Ok(CaptureCoverage {
            source_id: source.to_owned(),
            through: through.to_string(),
            status: if definite {
                CaptureCoverageStatus::Partial
            } else {
                CaptureCoverageStatus::Unknown
            },
            gaps: details
                .into_iter()
                .take(usize::from(MAX_GAPS))
                .map(|(position, Json(report))| RecordedCaptureGap {
                    position: position.to_string(),
                    report,
                })
                .collect(),
            truncated,
        })
    }
}
