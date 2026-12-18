//! Reconcile the exact producer streams at the admitted attempt cutoff.
//!
//! The consumer must account for absent reports, collection loss and
//! incomplete attachments even when the native task itself succeeded.

use memscope_protocol::evidence::JournalPosition;
use sqlx::PgConnection;

use super::{
    AttemptCompletion, CaptureEnd, CaptureEndGap, CaptureReportIssue, DrainOutcome, SourceEnding,
};
use crate::experiments::{ExperimentError, JournalAdmission};
use crate::journal::CaptureCompletion;
use crate::journal::{reconcile_stream, valid_stream_id};

/// Qualify both registered sources within the actual arm and fixed Journal cut.
pub(in crate::experiments) async fn reconcile(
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
