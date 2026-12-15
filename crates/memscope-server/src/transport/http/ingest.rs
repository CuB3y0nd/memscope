//! HTTP ingest restricted to the source's reporting credential.

use axum::extract::{Path, State};
use axum::http::{HeaderMap, StatusCode};
use axum::routing::post;
use axum::{Json, Router};
use memscope_core::{Journal, Receipt};
use memscope_protocol::EventBatch;

use super::session::Updates;
use super::{ApiError, bearer};

/// Mount SDK reporting routes independently of browser session access.
pub(super) fn router(journal: Journal, updates: Updates) -> Router {
    Router::new()
        .route("/events", post(append))
        .route("/sources/{source_id}/connection", post(confirm_connection))
        .with_state(Ingest { journal, updates })
}

/// Ingest can notify readers after a successful distributed report commits.
#[derive(Clone)]
struct Ingest {
    /// Target-registered Core write path.
    journal: Journal,
    /// Coalesces reader wakeups independently of observation durability.
    updates: Updates,
}

/// Confirm the caller's own reporting source and wake authorized browser readers.
async fn confirm_connection(
    State(ingest): State<Ingest>,
    headers: HeaderMap,
    Path(source_id): Path<String>,
) -> Result<StatusCode, ApiError> {
    ingest
        .journal
        .confirm_sdk_connection(bearer(&headers), &source_id)
        .await?;
    ingest.updates.notify();
    Ok(StatusCode::NO_CONTENT)
}

/// Submit a bounded batch to Core under the reporting source's ingest credential.
///
/// All observations in the batch commit together. Each receipt returns the
/// committed Journal position, and an identical retry returns the same position.
///
/// # Errors
///
/// Core rejects unauthorized event kinds, invalid batches, and conflicting
/// observations that reuse a stored identity.
async fn append(
    State(ingest): State<Ingest>,
    headers: HeaderMap,
    Json(batch): Json<EventBatch>,
) -> Result<Json<Vec<Receipt>>, ApiError> {
    let receipts = ingest.journal.append(bearer(&headers), batch).await?;
    ingest.updates.notify();
    Ok(Json(receipts))
}
