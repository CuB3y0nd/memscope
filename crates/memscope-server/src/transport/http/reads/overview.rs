//! Authorized Workbench analytics endpoints.

use axum::Json;
use axum::extract::{Query, State};
use axum::routing::get;
use memscope_core::Journal;
use memscope_protocol::overview::{DailyChecks, Overview};
use serde::Deserialize;

use super::{ApiError, Bearer};

/// Register summary and drill-down under the standard Workbench read middleware.
pub(super) fn routes() -> axum::Router<Journal> {
    axum::Router::new()
        .route("/overview", get(overview))
        .route("/overview/checks", get(daily_checks))
}

/// Local calendar range for the aggregate dashboard.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Window {
    zone: String,
    days: u8,
}

/// Exact authorized day and optional continuation for the detail list.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Day {
    zone: String,
    day: String,
    after: Option<String>,
}

/// Summarize checks and current work under the same grant as their evidence.
async fn overview(
    State(journal): State<Journal>,
    Query(window): Query<Window>,
    bearer: Bearer,
) -> Result<Json<Overview>, ApiError> {
    Ok(Json(
        journal
            .overview(bearer.token(), &window.zone, window.days)
            .await?,
    ))
}

/// Follow a calendar bucket back to recorded check results.
async fn daily_checks(
    State(journal): State<Journal>,
    Query(day): Query<Day>,
    bearer: Bearer,
) -> Result<Json<DailyChecks>, ApiError> {
    Ok(Json(
        journal
            .overview_checks(bearer.token(), &day.zone, &day.day, day.after.as_deref())
            .await?,
    ))
}
