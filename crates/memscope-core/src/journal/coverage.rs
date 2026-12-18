//! Source-local delivery reports and coverage at a fixed Journal cut.

mod reconciliation;

pub use reconciliation::{CaptureCompletion, CaptureReconciliation};
pub(crate) use reconciliation::{decimal_count, reconcile_stream};

use memscope_protocol::coverage::RecordedRunGap;
use memscope_protocol::coverage::{CaptureCoverage, CaptureCoverageQuery, CaptureCoverageStatus};
use memscope_protocol::coverage::{CaptureGap, CaptureGapReason, RecordedCaptureGap};
use memscope_protocol::coverage::{RunCaptureCoverage, RunSourceCoverage};
use memscope_protocol::evidence::JournalPosition;
use memscope_protocol::observation::Observation;
use sqlx::{PgConnection, types::Json};

use crate::evidence::valid_event_id;
use crate::{Error, Journal};

/// Maximum stored reports per batch and returned reports per read.
pub(crate) const MAX_GAPS: u8 = 32;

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

/// Reject an observation that contradicts a prior report for its stream slot.
///
/// An acknowledgement report can coexist with a committed observation.
/// Two explicit task or session identities for the same slot conflict.
pub(crate) async fn check_observation(
    connection: &mut PgConnection,
    source: &str,
    observation: &Observation,
) -> Result<(), Error> {
    let Some(sequence) = observation.sequence else {
        return Ok(());
    };
    let conflicts: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM journal_capture_gaps
          WHERE source_id = $1 AND producer_id = $2 AND producer_epoch = $3
            AND first_sequence <= $4 AND last_sequence >= $4
            AND (definite OR report ->> 'run_id' <> $5 OR report ->> 'session_id' <> $6))",
    )
    .bind(source)
    .bind(&observation.producer_id)
    .bind(&observation.producer_epoch)
    .bind(sequence.get())
    .bind(&observation.run_id)
    .bind(&observation.session_id)
    .fetch_one(connection)
    .await?;
    if conflicts {
        Err(Error::Conflict)
    } else {
        Ok(())
    }
}

/// Store one report idempotently inside the locked observation transaction.
///
/// Definite reports cannot contradict an observed sequence. An unconfirmed
/// acknowledgement can coexist with a committed observation at that sequence.
/// An overlapping report cannot contradict the known task or session of an
/// observation or another report. Omitted scope asserts no competing identity.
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
    // Both scans use the same source-local identity and inclusive range.
    // SQL inequality excludes unknown scope on either side.
    let conflicts: bool = sqlx::query_scalar(
        "SELECT EXISTS(
            SELECT 1 FROM journal_events
             WHERE source_id = $1 AND producer_id = $2 AND producer_epoch = $3
               AND producer_sequence BETWEEN $4 AND $5
               AND ($6 OR run_id <> $7 OR session_id <> $8)
         ) OR EXISTS(
            SELECT 1 FROM journal_capture_gaps
             WHERE source_id = $1 AND producer_id = $2 AND producer_epoch = $3
               AND first_sequence <= $5 AND last_sequence >= $4
               AND (report ->> 'run_id' <> $7 OR report ->> 'session_id' <> $8)
         )",
    )
    .bind(source)
    .bind(&report.producer_id)
    .bind(&report.producer_epoch)
    .bind(report.first_sequence.get())
    .bind(report.last_sequence.get())
    .bind(report.reason != CaptureGapReason::AcknowledgementUnconfirmed)
    .bind(&report.run_id)
    .bind(&report.session_id)
    .fetch_one(&mut *connection)
    .await?;
    if conflicts {
        return Err(Error::Conflict);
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
    /// Read the current cut only if this capture source is registered.
    async fn capture_source_position(&self, source: &str) -> Result<i64, Error> {
        sqlx::query_scalar(
            "SELECT position FROM journal_cursor
              WHERE EXISTS(SELECT 1 FROM journal_sources WHERE source_id = $1)",
        )
        .bind(source)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)
    }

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
        let current = self.capture_source_position(source).await?;
        let through = match query.through {
            Some(value) => JournalPosition::try_from(value)
                .map(JournalPosition::get)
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

/// Read both sources in the caller's authorized task snapshot.
///
/// The caller has already established the run's session and registered pair.
/// A report that names only a session or uses a different session is not
/// attributable to this task, even when the producer stream is shared.
pub(crate) async fn run_coverage(
    connection: &mut PgConnection,
    backend: &str,
    execution: &str,
    run: &str,
    session: Option<&str>,
    through: i64,
) -> Result<RunCaptureCoverage, Error> {
    let backend = read_run_source(connection, backend, run, session, through).await?;
    let execution = read_run_source(connection, execution, run, session, through).await?;
    Ok(RunCaptureCoverage {
        through: through.to_string(),
        sources: [backend, execution],
    })
}

/// Read bounded report details and the loss status over the full matched scope.
async fn read_run_source(
    connection: &mut PgConnection,
    source: &str,
    run: &str,
    session: Option<&str>,
    through: i64,
) -> Result<RunSourceCoverage, Error> {
    const DETAIL_LIMIT: u8 = 8;
    // Status includes losses outside the detail limit. Each scan can use the
    // task index without collecting all matching reports in memory.
    let rows: Vec<(i64, Json<CaptureGap>, bool)> = sqlx::query_as(
        "WITH matching AS NOT MATERIALIZED (
            SELECT position, report, definite FROM journal_capture_gaps
            WHERE source_id = $1 AND report ->> 'run_id' = $2
              AND (report ->> 'session_id') IS NOT DISTINCT FROM $3 AND position <= $4
         )
         SELECT position, report, EXISTS(SELECT 1 FROM matching WHERE definite)
         FROM matching ORDER BY position DESC LIMIT $5",
    )
    .bind(source)
    .bind(run)
    .bind(session)
    .bind(through)
    .bind(i64::from(DETAIL_LIMIT) + 1)
    .fetch_all(connection)
    .await?;
    let status = if rows.first().is_some_and(|(_, _, definite)| *definite) {
        CaptureCoverageStatus::Partial
    } else {
        CaptureCoverageStatus::Unknown
    };
    let truncated = rows.len() > usize::from(DETAIL_LIMIT);
    Ok(RunSourceCoverage {
        source_id: source.to_owned(),
        status,
        gaps: rows
            .into_iter()
            .take(usize::from(DETAIL_LIMIT))
            .map(|(position, Json(report), _)| RecordedRunGap {
                position: position.to_string(),
                report: report.into(),
            })
            .collect(),
        truncated,
    })
}
