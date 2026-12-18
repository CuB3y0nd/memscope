//! Ingest attributable provider totals from a trusted executor.
//!
//! Provider notifications may repeat or contain cumulative counters. Each
//! attempt has one stable ID, including failures. A final observation can
//! complete an earlier partial report but cannot rewrite its measured work.

use memscope_protocol::experiment::ExperimentRef;
use memscope_protocol::finding::FindingRef;
use serde::{Deserialize, Serialize};
use sqlx::{PgConnection, postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use crate::Error;
use crate::journal::decimal_count;

/// Bind a turn to a public review, one prepared investigation, or one
/// approved published experiment. Do not import hidden evaluator records.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Work {
    Review { check_id: String },
    Investigation { finding: FindingRef },
    Control { experiment: ExperimentRef },
    Treatment { experiment: ExperimentRef },
    Recheck { application_id: Uuid },
}

impl Work {
    /// Revalidate the local public resource before accepting attributable work.
    async fn authorize(&self, tx: &mut PgConnection) -> Result<(), Error> {
        let allowed: bool = match self {
            Self::Review { check_id } => {
                sqlx::query_scalar(
                    "SELECT EXISTS (
                    SELECT FROM check_attempts a JOIN check_registrations r USING (registration_id)
                    JOIN check_bindings b USING (approval_id)
                    WHERE a.attempt_id = $1 AND NOT b.private
                )",
                )
                .bind(check_id)
                .fetch_one(tx)
                .await?
            }
            Self::Investigation { finding } => {
                sqlx::query_scalar(
                    "SELECT EXISTS (
                    SELECT FROM finding_investigations i JOIN public_finding_revisions f
                    ON f.revision = i.finding_revision
                    WHERE f.finding_id = $1 AND f.revision::text = $2
                )",
                )
                .bind(&finding.id)
                .bind(&finding.revision)
                .fetch_one(tx)
                .await?
            }
            Self::Recheck { application_id } => {
                sqlx::query_scalar(
                    "SELECT EXISTS (
                        SELECT FROM repair_applications a
                        JOIN finding_experiments f ON f.revision = a.comparison_revision
                        WHERE a.application_id = $1 AND a.reservation IS NOT NULL
                          AND f.withdrawn_at IS NULL
                    )",
                )
                .bind(application_id)
                .fetch_one(tx)
                .await?
            }
            Self::Control { experiment } | Self::Treatment { experiment } => {
                sqlx::query_scalar(
                    "SELECT EXISTS (
                    SELECT FROM finding_experiments WHERE experiment_id = $1
                    AND revision::text = $2 AND withdrawn_at IS NULL
                )",
                )
                .bind(experiment.id)
                .bind(&experiment.revision)
                .fetch_one(tx)
                .await?
            }
        };
        if !allowed {
            return Err(Error::NotFound);
        }
        Ok(())
    }
}

/// Serialize large token counters without losing precision in JavaScript.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
struct Counter(#[serde(with = "decimal_count")] u64);

/// Provider-reported cumulative buckets. Reasoning already included in
/// output must not be counted again. Unknown usage has no token record.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Tokens {
    #[serde(with = "decimal_count")]
    input: u64,
    cached_input: Option<Counter>,
    output: Option<Counter>,
}

/// Effective decimal Credits per million tokens at the observed speed and
/// plan. Keep provenance with the numbers instead of embedding current rates.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct RateCard {
    source: String,
    date: String,
    input: String,
    cached_input: String,
    output: String,
}

#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
enum Outcome {
    Pending,
    Completed,
    Failed,
    Cancelled,
}

/// One observation of a single measured invocation. Use the same identity
/// across notifications, a new one for each retry, and keep elapsed time
/// even when cancellation prevented the provider reporting final usage.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UsageReceipt {
    attempt_id: Uuid,
    subject: Work,
    provider: String,
    model: String,
    speed: Option<String>,
    reasoning: Option<String>,
    outcome: Outcome,
    #[serde(with = "decimal_count")]
    elapsed_ms: u64,
    tokens: Option<Tokens>,
    rates: Option<RateCard>,
    charged_credits: Option<String>,
}

impl UsageReceipt {
    /// Reject ambiguous buckets, invented local charges, and unauditable pricing.
    fn validate(&self) -> Result<(), Error> {
        let invalid_label = |value: &str| {
            value.is_empty() || value.len() > 128 || value.chars().any(char::is_control)
        };
        if self.attempt_id.is_nil()
            || !matches!(self.provider.as_str(), "codex" | "local")
            || invalid_label(&self.model)
            || self.speed.as_deref().is_some_and(invalid_label)
            || self.reasoning.as_deref().is_some_and(invalid_label)
            || self
                .tokens
                .as_ref()
                .is_some_and(|t| t.cached_input.is_some_and(|cached| cached.0 > t.input))
            || self
                .charged_credits
                .as_ref()
                .is_some_and(|raw| !super::decimal(raw))
            || (self.provider == "local"
                && (self.rates.is_some() || self.charged_credits.is_some()))
            || self.rates.as_ref().is_some_and(|r| {
                self.speed.is_none()
                    || !r.source.starts_with("https://")
                    || r.source.len() > 512
                    || r.date.parse::<jiff::civil::Date>().is_err()
                    || ![&r.input, &r.cached_input, &r.output]
                        .iter()
                        .all(|value| super::decimal(value))
            })
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        Ok(())
    }

    /// Only increasing cumulative observations or an exact retry can be
    /// accepted. Late pricing or confirmed billing may fill a missing value.
    fn succeeds(&self, earlier: &Self) -> bool {
        self.subject == earlier.subject
            && self.provider == earlier.provider
            && self.model == earlier.model
            && self.reasoning == earlier.reasoning
            && self.speed == earlier.speed
            && earlier
                .rates
                .as_ref()
                .is_none_or(|v| Some(v) == self.rates.as_ref())
            && earlier
                .charged_credits
                .as_ref()
                .is_none_or(|v| Some(v) == self.charged_credits.as_ref())
            && if earlier.outcome == Outcome::Pending {
                self.elapsed_ms >= earlier.elapsed_ms
                    && earlier.tokens.as_ref().is_none_or(|old| {
                        self.tokens.as_ref().is_some_and(|new| {
                            new.input >= old.input
                                && new.output >= old.output
                                && new.cached_input >= old.cached_input
                        })
                    })
            } else {
                self.outcome == earlier.outcome
                    && self.elapsed_ms == earlier.elapsed_ms
                    && earlier
                        .tokens
                        .as_ref()
                        .is_none_or(|v| Some(v) == self.tokens.as_ref())
            }
    }
}

/// Reconcile a provider receipt as the local owner and return its durable identity.
/// The operation never runs a model or grants permission to spend.
///
/// # Errors
/// Rejects cross-resource attribution, unrecognized owners, decreasing cumulative
/// counters and conflicting terminal reports.
pub async fn record_usage(url: &str, receipt: UsageReceipt) -> Result<Uuid, Error> {
    receipt.validate()?;
    let pool = PgPoolOptions::new().max_connections(1).connect(url).await?;
    let mut tx = pool.begin().await?;
    receipt.subject.authorize(&mut tx).await?;
    let terminal = receipt.outcome != Outcome::Pending;
    let inserted = sqlx::query(
        "INSERT INTO work_receipts (attempt_id, subject, provider, model, receipt, final)
         VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT DO NOTHING",
    )
    .bind(receipt.attempt_id)
    .bind(Json(&receipt.subject))
    .bind(&receipt.provider)
    .bind(&receipt.model)
    .bind(Json(&receipt))
    .bind(terminal)
    .execute(&mut *tx)
    .await?;
    if inserted.rows_affected() == 0 {
        let Json(earlier) = sqlx::query_scalar::<_, Json<UsageReceipt>>(
            "SELECT receipt FROM work_receipts WHERE attempt_id = $1 FOR UPDATE",
        )
        .bind(receipt.attempt_id)
        .fetch_one(&mut *tx)
        .await?;
        if !receipt.succeeds(&earlier) {
            return Err(Error::Conflict);
        }
        if receipt != earlier {
            sqlx::query(
                "UPDATE work_receipts SET receipt = $2, final = $3, updated_at = clock_timestamp()
                 WHERE attempt_id = $1",
            )
            .bind(receipt.attempt_id)
            .bind(Json(&receipt))
            .bind(terminal)
            .execute(&mut *tx)
            .await?;
        }
    }
    tx.commit().await?;
    Ok(receipt.attempt_id)
}
