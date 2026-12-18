//! Compare a caller's finite producer claim with committed delivery evidence.

use memscope_protocol::coverage::ProducerSequence;
use memscope_protocol::evidence::JournalPosition;
use serde::{Deserialize, Serialize};
use sqlx::PgConnection;

use super::valid_stream_id;
use crate::{Error, Journal};

/// Claimed boundary of one finite producer epoch within a registered source.
///
/// Select the source and producer from the replay registration and its report.
/// This is an audit input. A claimed end cannot authenticate a Runner attempt,
/// close a source, or establish that other expected producers reported.
#[derive(Clone, Copy, Debug)]
pub struct CaptureCompletion<'a> {
    /// Source whose ingest grant was used for this stream.
    pub source_id: &'a str,
    /// Collector identity from the report.
    pub producer_id: &'a str,
    /// Collector epoch from the report.
    pub producer_epoch: &'a str,
    /// Last allocated position, or `None` if the producer claims an empty epoch.
    pub last_allocated_sequence: Option<ProducerSequence>,
}

/// Independent counts and report signals for a single claimed sequence range.
///
/// These results describe numbered observations and reported gaps at one
/// Journal cut. They do not assess attached content or native coverage.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CaptureReconciliation {
    /// Number of committed numbered observations in the claimed prefix.
    #[serde(with = "decimal_count")]
    pub observed: u64,
    /// Prefix positions without a committed observation, including reported losses.
    #[serde(with = "decimal_count")]
    pub missing: u64,
    /// A definite loss report intersects the claimed prefix.
    pub definite_loss_reported: bool,
    /// An uncertain receipt intersects the prefix and may coexist with a commit.
    pub unconfirmed_acknowledgement_reported: bool,
    /// A committed sequence or report extends past the claimed end.
    pub beyond_end: bool,
}

/// Preserve 64-bit counts across JSON readers with limited number precision.
pub(crate) mod decimal_count {
    use serde::{Deserialize, Deserializer, Serializer, de::Error};

    /// Write the complete count as a decimal string.
    pub fn serialize<S: Serializer>(value: &u64, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.collect_str(value)
    }

    /// Reject ambiguous encodings and out-of-range counts.
    pub fn deserialize<'de, D: Deserializer<'de>>(deserializer: D) -> Result<u64, D::Error> {
        let text = String::deserialize(deserializer)?;
        let value: u64 = text.parse().map_err(D::Error::custom)?;
        if value.to_string() != text {
            return Err(D::Error::custom("count must be a canonical decimal string"));
        }
        Ok(value)
    }
}

impl Journal {
    /// Check the declared sequence prefix against a fixed authorized Journal cut.
    ///
    /// Compare the source, producer and epoch as a single scope. A missing report
    /// cannot be represented by an empty prefix. The result compares submitted
    /// claims and retained evidence without storing the claim or upgrading
    /// coverage. A producer can span several tasks and prior sessions.
    ///
    /// # Errors
    /// Returns an error for invalid read credentials, an unregistered source,
    /// invalid producer or epoch IDs, a future cut, or unavailable storage.
    pub async fn reconcile_capture(
        &self,
        token: &str,
        through: JournalPosition,
        completion: CaptureCompletion<'_>,
    ) -> Result<CaptureReconciliation, Error> {
        self.authorize_read(token)?;
        if !valid_stream_id(completion.producer_id) || !valid_stream_id(completion.producer_epoch) {
            return Err(Error::InvalidEvidenceRequest);
        }

        if through.get() > self.capture_source_position(completion.source_id).await? {
            return Err(Error::InvalidEvidenceRequest);
        }
        let mut connection = self.pool.acquire().await?;
        reconcile_stream(&mut connection, through, completion).await
    }
}

/// Reconcile a scoped stream at a validated cut using the caller's read snapshot.
pub(crate) async fn reconcile_stream(
    connection: &mut PgConnection,
    through: JournalPosition,
    completion: CaptureCompletion<'_>,
) -> Result<CaptureReconciliation, Error> {
    // A bound below zero gives an empty prefix. All checks use the same
    // immutable cut and target the selected indexed stream.
    let end = completion
        .last_allocated_sequence
        .map_or(-1, ProducerSequence::get);
    let (observed, lost, uncertain, beyond): (i64, bool, bool, bool) = sqlx::query_as(
            "WITH observations AS (
                 SELECT count(*) AS observed
                 FROM journal_events
                 WHERE source_id = $1 AND producer_id = $2 AND producer_epoch = $3
                   AND position <= $4 AND producer_sequence BETWEEN 0 AND $5
             ), reports AS (
                 SELECT coalesce(bool_or(definite) FILTER (WHERE first_sequence <= $5), false) AS lost,
                        coalesce(bool_or(NOT definite) FILTER (WHERE first_sequence <= $5), false) AS uncertain,
                        coalesce(max(last_sequence) > $5, false) AS beyond
                 FROM journal_capture_gaps
                 WHERE source_id = $1 AND producer_id = $2 AND producer_epoch = $3
                   AND position <= $4
             )
             SELECT observed, lost, uncertain, reports.beyond OR EXISTS (
                 SELECT 1 FROM journal_events
                 WHERE source_id = $1 AND producer_id = $2 AND producer_epoch = $3
                   AND position <= $4 AND producer_sequence > $5
             )
             FROM observations CROSS JOIN reports",
        )
        .bind(completion.source_id)
        .bind(completion.producer_id)
        .bind(completion.producer_epoch)
        .bind(through.get())
        .bind(end)
        .fetch_one(connection)
        .await?;

    let observed = u64::try_from(observed).map_err(|_| Error::InvalidEvidenceRequest)?;
    // The maximum supported sequence is i64::MAX. Its prefix contains one
    // more than i64::MAX slots, so count missing positions without a signed sum.
    let slots = u64::try_from(end).map_or(0, |end| end + 1);
    let missing = slots
        .checked_sub(observed)
        .ok_or(Error::InvalidEvidenceRequest)?;
    Ok(CaptureReconciliation {
        observed,
        missing,
        definite_loss_reported: lost,
        unconfirmed_acknowledgement_reported: uncertain,
        beyond_end: beyond,
    })
}
