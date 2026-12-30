//! Ingest attributable provider totals from a trusted executor.
//!
//! Provider notifications may repeat or contain cumulative counters. Each
//! attempt has one stable ID, including failures. A final observation can
//! complete an earlier partial report but cannot rewrite its measured work.

use memscope_protocol::experiment::ExperimentRef;
use memscope_protocol::finding::{FindingRef, InvestigationStop};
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
    Review {
        check_id: String,
    },
    Screening {
        jobs: Vec<String>,
    },
    ProbeReview {
        finding: FindingRef,
        round: i16,
    },
    Verification {
        finding: FindingRef,
        experiment: Uuid,
        round: i16,
    },
    Investigation {
        finding: FindingRef,
        round: i16,
    },
    Control {
        experiment: ExperimentRef,
    },
    Treatment {
        experiment: ExperimentRef,
    },
    Recheck {
        application_id: Uuid,
    },
}

impl Work {
    /// Bound the list of distinct pending identities that a single receipt
    /// may reserve. This limit never caps the number of observed writes.
    const MAX_SCREENING_JOBS: usize = 64;

    /// The account grant is scoped to the exact approved rule and current
    /// subjects. Rechecking a committed edit uses its original Finding.
    async fn authorize_dispatch(&self, tx: &mut PgConnection) -> Result<(), Error> {
        let allowed: bool = match self {
            Self::Screening { jobs } => {
                sqlx::query_scalar(
                    "SELECT count(*) = cardinality($1::text[])
                        AND count(DISTINCT w.approval_id) = 1
                     FROM public_check_work w JOIN check_attempts a USING (attempt_id)
                     JOIN enabled_reviews e ON e.approval_id = w.approval_id
                     WHERE w.pending AND a.job_id = ANY($1)",
                )
                .bind(jobs)
                .fetch_one(tx)
                .await?
            }
            Self::Investigation { finding, .. } | Self::ProbeReview { finding, .. } => {
                let round = self.round();
                if !matches!(round, 1..=3) {
                    return Err(Error::InvalidEvidenceRequest);
                }
                sqlx::query_scalar(
                    "SELECT EXISTS (SELECT FROM public_finding_revisions f
                     JOIN enabled_reviews e ON e.approval_id = f.result #>> '{check,id}'
                     JOIN finding_investigations i ON i.finding_revision = f.revision
                     LEFT JOIN finding_proposals p ON p.finding_revision = f.revision AND p.round = $3
                     LEFT JOIN finding_task_reviews t ON t.finding_revision = f.revision AND t.round = $3
                     WHERE f.current AND f.finding_id = $1 AND f.revision::text = $2
                       AND i.interrupted_at IS NULL
                       AND ($3 = 1 OR ($3 = 2 AND EXISTS (
                           SELECT FROM finding_task_reviews prior
                           WHERE prior.finding_revision = f.revision AND prior.round = 1 AND prior.feedback IS NOT NULL
                       )) OR ($3 = 3 AND EXISTS (
                           SELECT FROM finding_experiment_attempts prior
                           WHERE prior.finding_revision = f.revision AND prior.revisable
                       )))
                       AND CASE WHEN $4 THEN
                                              (p.proposal->>'replacement' IS NOT NULL OR jsonb_array_length(p.proposal->'related_edits')>0)
                                              AND ($3<3 OR jsonb_array_length(p.proposal->'related_edits')>0)
                                              AND t.finding_revision IS NULL
                                ELSE p.finding_revision IS NULL END)",
                )
                .bind(&finding.id)
                .bind(&finding.revision)
                .bind(round)
                .bind(matches!(self, Self::ProbeReview { .. }))
                .fetch_one(&mut *tx)
                .await?
            }
            Self::Verification {
                finding,
                experiment,
                round,
            } => {
                sqlx::query_scalar(
                    "SELECT EXISTS (SELECT FROM finding_experiment_attempts a
                     JOIN public_finding_revisions f ON f.revision=a.finding_revision
                     JOIN enabled_reviews e ON e.approval_id=f.result #>> '{check,id}'
                     JOIN finding_investigations i ON i.finding_revision=f.revision
                     WHERE f.current AND f.finding_id=$1 AND f.revision::text=$2
                       AND a.experiment_id=$3 AND a.stops IS NULL AND i.interrupted_at IS NULL
                       AND NOT EXISTS (SELECT FROM finding_experiments WHERE experiment_id=$3)
                       AND ($4 = 1 OR ($4 = 2 AND EXISTS(
                         SELECT FROM reserved_work w JOIN work_receipts r USING (attempt_id)
                         WHERE w.purpose='verification' AND w.identity=$3::text AND w.round=1
                           AND r.final AND r.receipt->>'outcome'='completed'
                       ))) FOR SHARE OF a)",
                )
                .bind(&finding.id)
                .bind(&finding.revision)
                .bind(experiment)
                .bind(round)
                .fetch_one(tx)
                .await?
            }
            Self::Recheck { application_id } => {
                sqlx::query_scalar(
                    "SELECT EXISTS (SELECT FROM repair_applications a
                     JOIN finding_experiments x ON x.revision = a.comparison_revision
                     JOIN public_finding_revisions f ON f.revision = x.finding_revision
                     JOIN enabled_reviews e ON e.approval_id = f.result #>> '{check,id}'
                     WHERE f.current AND a.application_id = $1 AND x.withdrawn_at IS NULL
                       AND a.reservation IS NOT NULL AND a.result IS NULL AND NOT a.recheck_interrupted)",
                )
                .bind(application_id)
                .fetch_one(tx)
                .await?
            }
            _ => false,
        };
        if !allowed {
            return Err(Error::Unauthorized);
        }
        Ok(())
    }

    fn round(&self) -> i16 {
        match self {
            Self::Investigation { round, .. }
            | Self::ProbeReview { round, .. }
            | Self::Verification { round, .. } => *round,
            _ => 1,
        }
    }

    /// Reserve each identity separately, even when the provider accepts a batch.
    async fn claim(&self, tx: &mut PgConnection, attempt: Uuid) -> Result<(), Error> {
        let (kind, keys) = match self {
            Self::Screening { jobs } => ("screening", jobs.clone()),
            Self::Investigation { finding, .. } => {
                ("investigation", vec![finding.revision.clone()])
            }
            Self::ProbeReview { finding, .. } => ("probe_review", vec![finding.revision.clone()]),
            Self::Verification { experiment, .. } => ("verification", vec![experiment.to_string()]),
            Self::Recheck { application_id } => ("recheck", vec![application_id.to_string()]),
            _ => return Err(Error::Unauthorized),
        };
        let inserted = sqlx::query(
            "INSERT INTO reserved_work (purpose, identity, attempt_id, round)
             SELECT $1, identity, $3, $4 FROM unnest($2::text[]) AS batch(identity)
             ON CONFLICT DO NOTHING",
        )
        .bind(kind)
        .bind(&keys)
        .bind(attempt)
        .bind(self.round())
        .execute(tx)
        .await?;
        if inserted.rows_affected() != keys.len() as u64 {
            return Err(Error::Conflict);
        }
        Ok(())
    }

    /// Revalidate the local public resource before accepting attributable work.
    async fn authorize(&self, tx: &mut PgConnection) -> Result<(), Error> {
        let allowed: bool = match self {
            Self::Screening { jobs } => {
                if jobs.is_empty() || jobs.len() > Self::MAX_SCREENING_JOBS {
                    return Err(Error::NotFound);
                }
                sqlx::query_scalar(
                    "SELECT count(*) = cardinality($1::text[])
                        AND count(DISTINCT b.approval_id) = 1
                     FROM check_attempts a JOIN check_registrations r USING (registration_id)
                     JOIN check_bindings b USING (approval_id)
                     WHERE a.job_id = ANY($1) AND NOT b.private",
                )
                .bind(jobs)
                .fetch_one(tx)
                .await?
            }
            Self::ProbeReview { finding, .. } => {
                sqlx::query_scalar(
                    "SELECT EXISTS (SELECT FROM public_finding_revisions f
                     WHERE f.finding_id = $1 AND f.revision::text = $2)",
                )
                .bind(&finding.id)
                .bind(&finding.revision)
                .fetch_one(tx)
                .await?
            }
            Self::Verification {
                finding,
                experiment,
                ..
            } => {
                sqlx::query_scalar(
                    "SELECT EXISTS (SELECT FROM public_finding_revisions f
                     JOIN finding_experiment_attempts a ON a.finding_revision=f.revision
                     WHERE f.finding_id=$1 AND f.revision::text=$2 AND a.experiment_id=$3)",
                )
                .bind(&finding.id)
                .bind(&finding.revision)
                .bind(experiment)
                .fetch_one(&mut *tx)
                .await?
            }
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
            Self::Investigation { finding, .. } => {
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
    #[serde(skip_serializing_if = "Option::is_none")]
    abstention: Option<InvestigationStop>,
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
            || !matches!(self.provider.as_str(), "codex" | "kimi" | "local")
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
            || self.abstention.is_some_and(|reason| {
                !matches!(self.subject, Work::Investigation { .. })
                    || self.provider == "local"
                    || self.outcome != Outcome::Completed
                    || self.tokens.is_none()
                    || !matches!(
                        reason,
                        InvestigationStop::Inconclusive
                            | InvestigationStop::UnsupportedTask
                            | InvestigationStop::MissingControl
                    )
            })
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
                    && self.abstention == earlier.abstention
                    && self.elapsed_ms == earlier.elapsed_ms
                    && earlier
                        .tokens
                        .as_ref()
                        .is_none_or(|v| Some(v) == self.tokens.as_ref())
            }
    }
}

/// A private worker must first reserve the exact subjects of its turn.
/// This serializes subscription dispatch with budget edits and receipts.
///
/// # Errors
/// Rejects superseded grants, missing receipts, disabled or exhausted budgets,
/// mismatched evidence and duplicate work, including partially overlapping batches.
pub async fn reserve_turn(url: &str, revision: &str, receipt: UsageReceipt) -> Result<Uuid, Error> {
    if receipt.outcome != Outcome::Pending
        || !matches!(receipt.provider.as_str(), "codex" | "kimi")
        || receipt.tokens.is_some()
        || receipt.elapsed_ms != 0
        || receipt.speed.as_deref() != Some("standard")
    {
        return Err(Error::InvalidEvidenceRequest);
    }
    store(url, receipt, Some(revision)).await
}

/// Reconcile a provider receipt as the local owner and return its durable identity.
/// The operation never runs a model or grants permission to spend.
///
/// # Errors
/// Rejects cross-resource attribution, unrecognized owners, decreasing cumulative
/// counters and conflicting terminal reports.
pub async fn record_usage(url: &str, receipt: UsageReceipt) -> Result<Uuid, Error> {
    store(url, receipt, None).await
}

/// Hold the same lock for reservation and reconciliation. Never grant a fresh
/// dispatch in response to a repeated receipt, even if its contents match.
async fn store(url: &str, receipt: UsageReceipt, reserve: Option<&str>) -> Result<Uuid, Error> {
    receipt.validate()?;
    let pool = PgPoolOptions::new().max_connections(1).connect(url).await?;
    let mut tx = pool.begin().await?;
    if matches!(receipt.provider.as_str(), "codex" | "kimi") {
        sqlx::query("LOCK TABLE review_budgets IN SHARE ROW EXCLUSIVE MODE")
            .execute(&mut *tx)
            .await?;
    }
    receipt.subject.authorize(&mut tx).await?;
    if receipt.abstention.is_some()
        && !sqlx::query_scalar::<_, bool>(
            "SELECT EXISTS (SELECT FROM work_receipts
             WHERE attempt_id = $1 AND dispatched_at IS NOT NULL)",
        )
        .bind(receipt.attempt_id)
        .fetch_one(&mut *tx)
        .await?
    {
        return Err(Error::InvalidEvidenceRequest);
    }
    if let Some(revision) = reserve {
        let status = super::summary(&mut tx).await?;
        let investigation = matches!(receipt.subject, Work::Investigation { .. });
        let profile = if investigation {
            &status.budget.analyst
        } else {
            &status.budget.reviewer
        };
        let supported = receipt.provider == profile.provider()
            && status.models.iter().any(|model| model.supports(profile))
            && receipt.model == profile.model
            && receipt.reasoning.as_deref().unwrap_or_default() == profile.reasoning;
        let provider_allowed = match receipt.provider.as_str() {
            "codex" => {
                status.budget.allow_credits
                    && !sqlx::query_scalar::<_, bool>(
                        "SELECT coalesce(sum(coalesce(charged_credits,estimate)), 0)
                            >= $1::text::numeric FROM measured_work WHERE provider = 'codex'",
                    )
                    .bind(&status.budget.credit_limit)
                    .fetch_one(&mut *tx)
                    .await?
            }
            "kimi" => {
                sqlx::query_scalar::<_, i64>(
                    "SELECT count(*) FROM measured_work WHERE provider = 'kimi'",
                )
                .fetch_one(&mut *tx)
                .await?
                    < i64::from(status.budget.unpriced_call_limit)
            }
            _ => false,
        };
        if status.budget.revision != revision
            || !supported
            || !provider_allowed
            || !matches!(
                status.online,
                memscope_protocol::operations::OnlineReview::Estimated
            )
        {
            return Err(Error::Conflict);
        }
        receipt.subject.authorize_dispatch(&mut tx).await?;
        if let Work::Verification { finding, .. } = &receipt.subject {
            let same_reviewer: bool = sqlx::query_scalar(
                "SELECT NOT EXISTS (
                    SELECT FROM work_receipts WHERE provider='codex'
                      AND subject->>'kind'='verification'
                      AND subject#>>'{finding,revision}'=$1 AND dispatched_at IS NOT NULL
                      AND (model <> $2 OR receipt->>'reasoning' IS DISTINCT FROM $3)
                )",
            )
            .bind(&finding.revision)
            .bind(&receipt.model)
            .bind(&receipt.reasoning)
            .fetch_one(&mut *tx)
            .await?;
            if !same_reviewer {
                return Err(Error::Conflict);
            }
        }
    }
    let terminal = receipt.outcome != Outcome::Pending;
    let inserted = sqlx::query(
        "INSERT INTO work_receipts (attempt_id, subject, provider, model, receipt, final, reserved_revision)
         VALUES ($1, $2, $3, $4, $5, $6, $7::text::bigint) ON CONFLICT DO NOTHING",
    )
    .bind(receipt.attempt_id)
    .bind(Json(&receipt.subject))
    .bind(&receipt.provider)
    .bind(&receipt.model)
    .bind(Json(&receipt))
    .bind(terminal)
    .bind(reserve)
    .execute(&mut *tx)
    .await?;
    if reserve.is_some() {
        if inserted.rows_affected() == 0 {
            return Err(Error::Conflict);
        }
        receipt.subject.claim(&mut tx, receipt.attempt_id).await?;
    } else if inserted.rows_affected() == 0 {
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

/// Whether the exact dispatched Analyst turn saved a proposal in its round.
///
/// # Errors
/// Returns a storage error if the private worker cannot resolve the receipt.
pub async fn turn_has_proposal(url: &str, attempt: Uuid) -> Result<bool, Error> {
    let pool = PgPoolOptions::new().max_connections(1).connect(url).await?;
    Ok(sqlx::query_scalar(
        "SELECT EXISTS (SELECT FROM reserved_work w JOIN work_receipts r USING (attempt_id)
         JOIN finding_proposals p ON p.finding_revision::text = w.identity AND p.round = w.round
         WHERE w.attempt_id = $1 AND w.purpose = 'investigation' AND r.dispatched_at IS NOT NULL)",
    )
    .bind(attempt)
    .fetch_one(&pool)
    .await?)
}

/// One non-replayable authorization. The owner chooses a reservation, never
/// a different model, reasoning level or MCP subject at launch.
#[derive(Serialize)]
pub struct Dispatch {
    /// Current model and effort matching the reservation.
    pub profile: memscope_protocol::operations::ModelProfile,
    /// Maximum seconds allowed by the exact budget revision.
    pub seconds: u32,
    /// The only subject whose evidence tools may be mounted, if any.
    pub investigation: Option<InvestigationGrant>,
}

/// Scope and planning round admitted by a consumed reservation.
#[derive(Serialize)]
pub struct InvestigationGrant {
    /// Exact current Finding.
    pub finding: FindingRef,
    /// First proposal or the single revision.
    pub round: i16,
}

/// Consume the reservation under the same budget lock used by its issuer.
/// A lost response after this returns requires reconciliation, never a retry.
///
/// # Errors
/// Rejects stale budgets or evidence, detached usage reports, repeated
/// launches and unsupported model choices before any evidence leaves the host.
pub async fn take_turn(url: &str, attempt: Uuid, provider: &str) -> Result<Dispatch, Error> {
    if !matches!(provider, "codex" | "kimi") {
        return Err(Error::InvalidEvidenceRequest);
    }
    let pool = PgPoolOptions::new().max_connections(1).connect(url).await?;
    let mut tx = pool.begin().await?;
    sqlx::query("LOCK TABLE review_budgets IN SHARE ROW EXCLUSIVE MODE")
        .execute(&mut *tx)
        .await?;
    let status = super::summary(&mut tx).await?;
    let Json(receipt) = sqlx::query_scalar::<_, Json<UsageReceipt>>(
        "UPDATE work_receipts SET dispatched_at = clock_timestamp()
         WHERE attempt_id = $1 AND provider = $2 AND NOT final
           AND reserved_revision::text = $3 AND dispatched_at IS NULL
           AND EXISTS (SELECT FROM reserved_work WHERE attempt_id = $1)
         RETURNING receipt",
    )
    .bind(attempt)
    .bind(provider)
    .bind(&status.budget.revision)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(Error::Conflict)?;
    receipt.subject.authorize_dispatch(&mut tx).await?;
    let provider_allowed = match provider {
        "codex" => status.budget.allow_credits,
        "kimi" => {
            sqlx::query_scalar::<_, i64>(
                "SELECT count(*) FROM measured_work WHERE provider = 'kimi'",
            )
            .fetch_one(&mut *tx)
            .await?
                <= i64::from(status.budget.unpriced_call_limit)
        }
        _ => unreachable!(),
    };
    let (profile, investigation) = match receipt.subject {
        Work::Investigation { finding, round } => (
            status.budget.analyst,
            Some(InvestigationGrant { finding, round }),
        ),
        _ => (status.budget.reviewer, None),
    };
    if !provider_allowed
        || profile.provider() != provider
        || !status.models.iter().any(|model| model.supports(&profile))
    {
        return Err(Error::Conflict);
    }
    tx.commit().await?;
    Ok(Dispatch {
        profile,
        seconds: status.budget.deadline_seconds,
        investigation,
    })
}
