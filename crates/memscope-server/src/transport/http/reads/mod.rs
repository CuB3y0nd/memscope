//! HTTP reads of authorized, retained Journal evidence.

mod activity;
mod findings;
mod memories;
mod overview;

use axum::extract::{Path, State};
use axum::middleware;
use axum::routing::get;
use axum::{Json, Router};
use memscope_core::Journal;
use memscope_protocol::check::CheckResult;

use super::session::{self, BrowserAccess};
use super::{ApiError, Bearer};

/// Mount evidence queries with the browser session and Core read boundary.
pub(super) fn router(journal: Journal, access: BrowserAccess) -> Router {
    Router::new()
        .route("/settings", get(settings))
        .route("/operations", get(operations))
        .route("/checks/pending", get(pending_checks))
        .route("/checks/{check_id}", get(check_result))
        .merge(findings::routes())
        .merge(activity::routes())
        .merge(memories::routes())
        .merge(overview::routes())
        .route_layer(middleware::from_fn_with_state(
            access,
            session::authorize_browser_read,
        ))
        .with_state(journal)
}

/// Open active work without preliminary privilege to read any attached body.
async fn pending_checks(
    State(journal): State<Journal>,
    bearer: Bearer,
) -> Result<Json<memscope_protocol::operations::ReviewQueue>, ApiError> {
    Ok(Json(journal.pending_checks(bearer.token()).await?))
}

/// Return only authorized, aggregate work and usage without raw evidence.
async fn operations(
    State(journal): State<Journal>,
    bearer: Bearer,
) -> Result<Json<memscope_protocol::operations::Operations>, ApiError> {
    Ok(Json(journal.operations(bearer.token()).await?))
}

/// Report which workflows this server actually exposes to the Workbench.
///
/// Read availability is a deployment capability. It does not claim capture
/// completeness for a particular source, memory, or run.
async fn settings(
    State(journal): State<Journal>,
    bearer: Bearer,
) -> Result<Json<serde_json::Value>, ApiError> {
    let capabilities = journal.workbench_capabilities(bearer.token()).await?;
    let availability = |enabled| if enabled { "available" } else { "unavailable" };
    Ok(Json(serde_json::json!({
        "capture_sources": capabilities.sources,
        "observations": "available",
        "findings": "available",
        "checks": "available",
        "experiments": "available",
        "analyst": availability(capabilities.analyst_enrolled),
        "apply": availability(capabilities.repair_decisions),
    })))
}

/// Read one exact result through the current Journal read grant.
async fn check_result(
    State(journal): State<Journal>,
    Path(check_id): Path<String>,
    bearer: Bearer,
) -> Result<Json<CheckResult>, ApiError> {
    Ok(Json(journal.check_result(bearer.token(), &check_id).await?))
}
