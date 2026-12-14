//! Reconcile one local restored attempt's reported stream endings with its Journal.

#[cfg(test)]
mod tests;

use std::collections::BTreeMap;

use memscope_protocol::{JournalPosition, ProducerSequence};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use sqlx::PgConnection;

use super::{ExperimentError, JournalAdmission};
use crate::journal::{decimal_count, reconcile_stream, valid_stream_id};
use crate::{CaptureCompletion, CaptureReconciliation};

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

/// Qualify both registered sources within the actual arm and fixed Journal cut.
pub(super) async fn reconcile(
    connection: &mut PgConnection,
    admitted: &JournalAdmission,
    through: JournalPosition,
    run_ids: &[String],
    completion: &AttemptCompletion,
) -> Result<CaptureEnd, ExperimentError> {
    let [backend, execution] = [&admitted.backend_source, &admitted.execution_source];
    let mut report_issues = Vec::from_iter(completion.issue);
    if completion
        .reports
        .keys()
        .any(|source| source != backend && source != execution)
    {
        report_issues.push(CaptureReportIssue::UnregisteredSource);
    }

    let mut sources = Vec::with_capacity(2);
    for source in [backend, execution] {
        let mut ending = SourceEnding {
            source_id: source.clone(),
            report: completion
                .reports
                .get(source)
                .and_then(Option::as_ref)
                .cloned(),
            reconciliation: None,
            gaps: Vec::new(),
        };
        match &ending.report {
            None => ending
                .gaps
                .push(if completion.reports.contains_key(source) {
                    CaptureEndGap::UnavailableReport
                } else {
                    CaptureEndGap::MissingReport
                }),
            Some(report)
                if !valid_stream_id(&report.producer_id)
                    || !valid_stream_id(&report.producer_epoch) =>
            {
                ending.gaps.push(CaptureEndGap::StreamMismatch);
            }
            Some(report) => {
                if report.last_allocated_sequence.is_none()
                    || report.earlier_epochs_omitted
                    || report.known_lost != 0
                    || report.unconfirmed != 0
                    || report.unsettled != 0
                    || report.delivery != DrainOutcome::Drained
                {
                    ending.gaps.push(CaptureEndGap::IncompleteReport);
                }
                let claim = CaptureCompletion {
                    source_id: source,
                    producer_id: &report.producer_id,
                    producer_epoch: &report.producer_epoch,
                    last_allocated_sequence: report.last_allocated_sequence,
                };
                let accounting = reconcile_stream(connection, through, claim).await?;
                if accounting.missing != 0
                    || accounting.definite_loss_reported
                    || accounting.unconfirmed_acknowledgement_reported
                    || accounting.beyond_end
                {
                    ending.gaps.push(CaptureEndGap::SequenceGap);
                }
                let (matches, incomplete_content) =
                    evidence_limits(connection, admitted.through, through, run_ids, claim).await?;
                if !matches {
                    ending.gaps.push(CaptureEndGap::StreamMismatch);
                }
                if incomplete_content {
                    ending.gaps.push(CaptureEndGap::IncompleteContent);
                }
                ending.reconciliation = Some(accounting);
            }
        }
        sources.push(ending);
    }
    let sources = sources
        .try_into()
        .map_err(|_| ExperimentError::Invalid("expected two registered sources"))?;
    Ok(CaptureEnd {
        through,
        sources,
        report_issues,
        claim_sha256: completion.digest()?,
    })
}

/// Verify the claim covers the attempt's only stream and its declared content.
///
/// Administrative state snapshots belong to the owner and do not allocate
/// SDK sequence numbers. Other observations in this isolated source must be
/// attributable to the claimed producer. Existing event and stream indexes
/// bound the reads to the authorized source and cutoff.
async fn evidence_limits(
    connection: &mut PgConnection,
    admitted: JournalPosition,
    through: JournalPosition,
    run_ids: &[String],
    claim: CaptureCompletion<'_>,
) -> Result<(bool, bool), sqlx::Error> {
    sqlx::query_as(
        "WITH events AS (
            SELECT event_id, source_id, run_id, producer_id, producer_epoch, producer_sequence
            FROM journal_events
            WHERE source_id = $1 AND position > $4 AND position <= $5
              AND observation #>> '{payload,kind}' <> 'state_observed'
         )
         SELECT NOT EXISTS (
             SELECT FROM unnest($6::text[]) required(run)
             WHERE NOT EXISTS (
                 SELECT FROM events WHERE run_id = required.run
                     AND producer_id = $2 AND producer_epoch = $3
                     AND producer_sequence IS NOT NULL
             )
         ) AND NOT EXISTS (
             SELECT FROM events WHERE
                 producer_id IS DISTINCT FROM $2 OR producer_epoch IS DISTINCT FROM $3
                 OR producer_sequence IS NULL OR (run_id IS NOT NULL AND NOT (run_id = ANY($6)))
         ) AND NOT EXISTS (
             SELECT FROM journal_events WHERE source_id = $1 AND position <= $4
                 AND producer_id = $2 AND producer_epoch = $3
         ) AND NOT EXISTS (
             SELECT FROM journal_capture_gaps WHERE source_id = $1 AND (
                 (position <= $4 AND producer_id = $2 AND producer_epoch = $3)
                 OR (position > $4 AND position <= $5 AND (producer_id <> $2 OR producer_epoch <> $3))
             )
         ),
         EXISTS (
             SELECT FROM events e JOIN content_refs r USING (source_id, event_id)
             JOIN content_objects o USING (content_id)
             WHERE NOT (o.source_complete AND o.verified)
         )",
    )
    .bind(claim.source_id)
    .bind(claim.producer_id)
    .bind(claim.producer_epoch)
    .bind(admitted.get())
    .bind(through.get())
    .bind(run_ids)
    .fetch_one(connection)
    .await
}
