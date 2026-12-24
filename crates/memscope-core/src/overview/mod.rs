//! Bounded, read-only projections for investigating current work and review history.

use jiff::civil::Date;
use jiff::tz::TimeZone;
use memscope_protocol::overview::{
    CheckDay, CodexUsage, ComparisonProgress, DailyCheck, DailyChecks, Overview, PriorityFinding,
    UseTiming,
};
use serde::Deserialize;
use sqlx::{FromRow, PgConnection, QueryBuilder, types::Json};

use crate::findings::{FINDING_QUERY, FindingRow};
use crate::{Error, Journal};

/// Group the authorized check window by local calendar day.
const TREND: &str = concat!(
    include_str!("calendar.sql"),
    include_str!("checks.sql"),
    include_str!("trend.sql")
);
/// Page the same check population for one selected day.
const DAILY: &str = concat!(
    include_str!("calendar.sql"),
    include_str!("checks.sql"),
    include_str!("day.sql")
);
/// Compare cost across the same visible period as the check outcomes.
const USAGE: &str = concat!(
    include_str!("calendar.sql"),
    include_str!("usd_reference.sql"),
    include_str!("usage.sql")
);
/// Read a small set of exact timings without loading request bodies.
const TIMING: &str = concat!(include_str!("calendar.sql"), include_str!("timing.sql"));

/// Maximum number of exact check references returned for one calendar day.
const PAGE_SIZE: u16 = 24;

/// Count all open findings and keep only the next few items for display.
#[derive(FromRow)]
struct Attention {
    open_findings: String,
    used_findings: String,
    awaiting_approval: String,
    capture_gaps_reported: bool,
    priority: Json<Vec<Priority>>,
}

/// Qualified evidence and repair signals used to order the selected Findings.
#[derive(Deserialize)]
struct Priority {
    revision: i64,
    verified_use: bool,
    awaiting_approval: bool,
    comparison: Option<ComparisonProgress>,
}

impl Journal {
    /// Read the current actionable counts and a window of local calendar days.
    ///
    /// # Errors
    /// Requires the Journal read grant and a supported zone and window (7 or 30 days).
    pub async fn overview(&self, token: &str, zone: &str, days: u8) -> Result<Overview, Error> {
        self.authorize_read(token)?;
        valid_zone(zone)?;
        if ![7, 30].contains(&days) {
            return Err(Error::InvalidEvidenceRequest);
        }
        let mut tx = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        let attention = sqlx::query_as::<_, Attention>(include_str!("priority.sql"))
            .bind(self.allow_repair_decisions)
            .fetch_one(&mut *tx)
            .await?;
        let priority = prioritized(&mut tx, attention.priority.0).await?;
        let (pending_checks, oldest_seconds) = sqlx::query_as(
            "SELECT count(*)::text,
                floor(extract(epoch FROM statement_timestamp() - min(created_at)))::bigint::text
             FROM public_check_work WHERE pending",
        )
        .fetch_one(&mut *tx)
        .await?;
        let window = i32::from(days);
        let days = sqlx::query_scalar::<_, Json<CheckDay>>(TREND)
            .bind(zone)
            .bind(window)
            .bind(Option::<String>::None)
            .fetch_all(&mut *tx)
            .await?
            .into_iter()
            .map(|Json(day)| day)
            .collect();
        let Json(usage) = sqlx::query_scalar::<_, Json<CodexUsage>>(USAGE)
            .bind(zone)
            .bind(window)
            .bind(Option::<String>::None)
            .fetch_one(&mut *tx)
            .await?;
        let use_timing = sqlx::query_scalar::<_, Json<UseTiming>>(TIMING)
            .bind(zone)
            .bind(window)
            .bind(Option::<String>::None)
            .fetch_all(&mut *tx)
            .await?
            .into_iter()
            .map(|Json(row)| row)
            .collect();
        tx.commit().await?;
        Ok(Overview {
            open_findings: attention.open_findings,
            used_findings: attention.used_findings,
            awaiting_approval: attention.awaiting_approval,
            pending_checks,
            oldest_seconds,
            capture_gaps_reported: attention.capture_gaps_reported,
            priority,
            days,
            usage,
            use_timing,
        })
    }

    /// Read the exact public results behind one chart day in the last 30 days.
    ///
    /// # Errors
    /// Requires the Journal read grant and valid zone and date arguments.
    pub async fn overview_checks(
        &self,
        token: &str,
        zone: &str,
        day: &str,
        after: Option<&str>,
    ) -> Result<DailyChecks, Error> {
        self.authorize_read(token)?;
        valid_zone(zone)?;
        let date = day
            .parse::<Date>()
            .map_err(|_| Error::InvalidEvidenceRequest)?;
        if date.to_string() != day || after.is_some_and(|id| id.len() > 128) {
            return Err(Error::InvalidEvidenceRequest);
        }
        let mut checks: Vec<_> = sqlx::query_scalar::<_, Json<DailyCheck>>(DAILY)
            .bind(zone)
            .bind(1_i32)
            .bind(day)
            .bind(after)
            .bind(i64::from(PAGE_SIZE) + 1)
            .fetch_all(&self.pool)
            .await?
            .into_iter()
            .map(|Json(check)| check)
            .collect();
        let truncated = checks.len() > usize::from(PAGE_SIZE);
        checks.truncate(usize::from(PAGE_SIZE));
        let next = checks
            .last()
            .filter(|_| truncated)
            .map(|last| last.id.clone());
        Ok(DailyChecks { checks, next })
    }
}

/// Validate the named zone before passing it to the Journal calendar projection.
fn valid_zone(zone: &str) -> Result<(), Error> {
    if zone.len() > 80 || TimeZone::get(zone).is_err() {
        return Err(Error::InvalidEvidenceRequest);
    }
    Ok(())
}

/// Read inbox rows at the same snapshot as the priority selection.
async fn prioritized(
    tx: &mut PgConnection,
    priority: Vec<Priority>,
) -> Result<Vec<PriorityFinding>, Error> {
    if priority.is_empty() {
        return Ok(Vec::new());
    }
    let ids: Vec<_> = priority.iter().map(|item| item.revision).collect();
    let mut query = QueryBuilder::new(FINDING_QUERY);
    query
        .push(" WHERE f.revision = ANY(")
        .push_bind(&ids)
        .push(") ORDER BY array_position(")
        .push_bind(&ids)
        .push(", f.revision)");
    let rows = query.build_query_as::<FindingRow>().fetch_all(tx).await?;
    let projection = priority
        .into_iter()
        .zip(rows)
        .map(|(item, row)| {
            debug_assert_eq!(item.revision, row.revision);
            PriorityFinding {
                entry: row.inbox_entry(),
                verified_use: item.verified_use,
                awaiting_approval: item.awaiting_approval,
                comparison: item.comparison,
            }
        })
        .collect();
    Ok(projection)
}
