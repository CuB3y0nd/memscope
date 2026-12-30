//! Shared review allowance and evidence-scoped metering.
//!
//! Journal reads expose public workloads in aggregate. Only the independent
//! owner can reconcile a provider receipt. An approved check never grants
//! permission to send its evidence outside the local deployment.

mod receipts;

pub use receipts::{
    Dispatch, UsageReceipt, record_usage, reserve_turn, take_turn, turn_has_proposal,
};

use memscope_protocol::check::CheckRef;
use memscope_protocol::operations::{
    AccountModel, OnlineReview, Operations, ReviewBudget, ReviewItem, ReviewQueue,
};
use sqlx::{PgConnection, types::Json};

use crate::{Error, Journal};

impl Journal {
    /// Resolve public work to exact event references, with pending judgments
    /// first. A page never grants new read authority or schedules analysis.
    ///
    /// # Errors
    /// Requires the Workbench operator's grant and current database access.
    pub async fn pending_checks(
        &self,
        token: &str,
        check: Option<&CheckRef>,
    ) -> Result<ReviewQueue, Error> {
        const PAGE_SIZE: u16 = 50;
        self.authorize_read(token)?;
        let rows = sqlx::query_scalar::<_, Json<ReviewItem>>(
            "SELECT jsonb_build_object(
                'check', jsonb_build_object('id', approval_id, 'revision', revision::text),
                'subject', jsonb_build_object('source_id', source_id, 'event_id', event_id),
                'through', through::text, 'check_id', CASE WHEN NOT pending THEN attempt_id END,
                'job_id', CASE WHEN pending THEN job_id END,
                'age_seconds', floor(extract(epoch FROM statement_timestamp() - created_at))::bigint::text)
             FROM public_check_work
             WHERE ($2::text IS NULL OR (approval_id = $2 AND revision::text = $3))
             ORDER BY pending DESC, created_at, attempt_id LIMIT $1",
        )
        .bind(i64::from(PAGE_SIZE) + 1)
        .bind(check.map(|check| &check.id))
        .bind(check.map(|check| &check.revision))
        .fetch_all(&self.pool).await?;
        let truncated = rows.len() > usize::from(PAGE_SIZE);
        let items = rows
            .into_iter()
            .take(usize::from(PAGE_SIZE))
            .map(|Json(row)| row)
            .collect();
        Ok(ReviewQueue { items, truncated })
    }

    /// Read model choices, the current budget, and dispatch eligibility.
    ///
    /// # Errors
    /// Requires the Workbench operator's grant and a consistent Journal read.
    pub async fn operations(&self, token: &str) -> Result<Operations, Error> {
        self.authorize_read(token)?;
        let mut tx = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        let summary = summary(&mut tx).await?;
        tx.commit().await?;
        Ok(summary)
    }

    /// Replace a known budget revision. Edits never erase historical spend or
    /// authorize a new account, network route, investigation or model request.
    ///
    /// # Errors
    /// Rejects stale revisions, malformed decimal values and unbounded settings.
    pub async fn set_budget(&self, token: &str, next: ReviewBudget) -> Result<Operations, Error> {
        self.authorize_read(token)?;
        if !decimal(&next.credit_limit)
            || (next.allow_credits
                && !next
                    .credit_limit
                    .contains(['1', '2', '3', '4', '5', '6', '7', '8', '9']))
            || next.unpriced_call_limit > 64
            || !(1..=900).contains(&next.deadline_seconds)
            || !next.analyst.valid()
            || !next.reviewer.valid()
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let mut tx = self.pool.begin().await?;
        sqlx::query("LOCK TABLE review_budgets IN SHARE ROW EXCLUSIVE MODE")
            .execute(&mut *tx)
            .await?;
        let current = summary(&mut tx).await?;
        if current.budget.revision != next.revision {
            return Err(Error::Conflict);
        }
        if [
            (&next.analyst, &current.budget.analyst),
            (&next.reviewer, &current.budget.reviewer),
        ]
        .into_iter()
        .any(|(chosen, saved)| {
            chosen != saved && !current.models.iter().any(|model| model.supports(chosen))
        }) {
            return Err(Error::InvalidEvidenceRequest);
        }
        let changed = sqlx::query(
            "INSERT INTO review_budgets (allow_credits, credit_limit, unpriced_call_limit,
                                         deadline_seconds, analyst, reviewer)
             SELECT $1, $2::text::numeric, $3, $4, $5, $6
             WHERE $7 = (SELECT max(revision)::text FROM review_budgets)",
        )
        .bind(next.allow_credits)
        .bind(next.credit_limit)
        .bind(i32::try_from(next.unpriced_call_limit).map_err(|_| Error::InvalidEvidenceRequest)?)
        .bind(i32::try_from(next.deadline_seconds).map_err(|_| Error::InvalidEvidenceRequest)?)
        .bind(Json(&next.analyst))
        .bind(Json(&next.reviewer))
        .bind(next.revision)
        .execute(&mut *tx)
        .await?;
        if changed.rows_affected() != 1 {
            return Err(Error::Conflict);
        }
        let value = summary(&mut tx).await?;
        tx.commit().await?;
        Ok(value)
    }
}

/// Replace the local account-model projection using the private deployment grant.
///
/// # Errors
/// Rejects invalid catalog entries and reports database failures.
pub async fn store_models(url: &str, models: &[AccountModel]) -> Result<(), Error> {
    if models.len() > 1000 || models.iter().any(|model| !model.valid()) {
        return Err(Error::InvalidEvidenceRequest);
    }
    let pool = sqlx::postgres::PgPoolOptions::new()
        .max_connections(1)
        .connect(url)
        .await?;
    sqlx::query(
        "INSERT INTO codex_models (singleton, models) VALUES (true, $1)
         ON CONFLICT (singleton) DO UPDATE SET models = excluded.models
         WHERE codex_models.models IS DISTINCT FROM excluded.models",
    )
    .bind(Json(models))
    .execute(&pool)
    .await?;
    Ok(())
}

/// Enroll a local, public, continuous check for estimated dispatch by a trusted
/// worker. This grant selects evidence only. A separate budget permits spending.
///
/// # Errors
/// Rejects hidden, inactive, non-continuous or otherwise ineligible checks.
pub async fn enroll(
    url: &str,
    check: &memscope_protocol::check::CheckRef,
) -> Result<memscope_protocol::check::CheckRef, Error> {
    let pool = sqlx::postgres::PgPoolOptions::new()
        .max_connections(1)
        .connect(url)
        .await?;
    let mut tx = pool.begin().await?;
    sqlx::query(
        "INSERT INTO review_enrollments (approval_id)
                 SELECT approval_id FROM check_bindings WHERE approval_id=$1 AND revision::text=$2
                 ON CONFLICT DO NOTHING",
    )
    .bind(&check.id)
    .bind(&check.revision)
    .execute(&mut *tx)
    .await?;
    sqlx::query(
        "SELECT 1 FROM enabled_reviews e JOIN check_bindings b USING (approval_id)
                 WHERE e.approval_id=$1 AND b.revision::text=$2",
    )
    .bind(&check.id)
    .bind(&check.revision)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(Error::InvalidEvidenceRequest)?;
    tx.commit().await?;
    Ok(check.clone())
}

/// Fixed point only. Do not permit signed amounts, non-finite values,
/// exponents, or silent rounding of a smaller approval into a larger one.
fn decimal(raw: &str) -> bool {
    let (whole, fraction) = raw
        .split_once('.')
        .map_or((raw, None), |(w, f)| (w, Some(f)));
    (1..=10).contains(&whole.len())
        && (whole.len() == 1 || !whole.starts_with('0'))
        && whole.bytes().all(|b| b.is_ascii_digit())
        && fraction
            .is_none_or(|f| (1..=6).contains(&f.len()) && f.bytes().all(|b| b.is_ascii_digit()))
}

/// Keep dispatch closed for unfinished work and enforce both Credit and
/// bounded unpriced allowances.
async fn summary(tx: &mut PgConnection) -> Result<Operations, Error> {
    let Json(budget) = sqlx::query_scalar::<_, Json<ReviewBudget>>(
        "SELECT jsonb_build_object('revision', revision::text, 'credit_limit', trim_scale(credit_limit)::text,
                  'allow_credits', allow_credits, 'unpriced_call_limit', unpriced_call_limit,
                  'deadline_seconds', deadline_seconds, 'analyst', analyst, 'reviewer', reviewer)
         FROM review_budgets ORDER BY revision DESC LIMIT 1",
    ).fetch_one(&mut *tx).await?;
    let (open, credit_reached, unpriced_used): (bool, bool, i64) = sqlx::query_as(
        "SELECT coalesce(bool_or(NOT final OR (provider = 'codex'
                    AND estimate IS NULL AND charged_credits IS NULL)), false),
                coalesce(sum(coalesce(charged_credits,estimate))
                    FILTER (WHERE provider = 'codex'), 0) >= $1::text::numeric,
                count(*) FILTER (WHERE provider = 'kimi')
         FROM measured_work WHERE provider IN ('codex', 'kimi')",
    )
    .bind(&budget.credit_limit)
    .fetch_one(&mut *tx)
    .await?;
    let credit_available = budget.allow_credits && !credit_reached;
    let unpriced_available = unpriced_used < i64::from(budget.unpriced_call_limit);
    let online = if open {
        OnlineReview::PendingReceipt
    } else if sqlx::query_scalar::<_, bool>("SELECT EXISTS(SELECT FROM enabled_reviews)")
        .fetch_one(&mut *tx)
        .await?
    {
        if credit_available || unpriced_available {
            OnlineReview::Estimated
        } else if (budget.allow_credits && credit_reached)
            || (budget.unpriced_call_limit > 0 && !unpriced_available)
        {
            OnlineReview::LimitReached
        } else {
            OnlineReview::Paused
        }
    } else {
        OnlineReview::ManualOnly
    };
    let Json(models) = sqlx::query_scalar::<_, Json<Vec<AccountModel>>>(
        "SELECT coalesce((SELECT models FROM codex_models WHERE singleton), '[]'::jsonb)",
    )
    .fetch_one(tx)
    .await?;
    Ok(Operations {
        budget,
        models,
        online,
    })
}

#[cfg(test)]
mod tests {
    use super::decimal;

    #[test]
    fn admission_requires_an_exact_unsigned_amount() {
        for valid in ["0", "0.25", "0.000001", "9999999999.999999"] {
            assert!(decimal(valid));
        }
        for invalid in [
            "",
            ".1",
            "1.",
            "0.0000001",
            "00.1",
            "-1",
            "+2",
            "1e4",
            "NaN",
            "12345678901",
        ] {
            assert!(!decimal(invalid), "{invalid}");
        }
    }
}
