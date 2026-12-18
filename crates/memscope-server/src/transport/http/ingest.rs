//! HTTP ingest restricted to the source's reporting credential.

use axum::extract::State;
use axum::http::{HeaderMap, header};
use axum::response::IntoResponse;
use axum::routing::post;
use axum::{Json, Router};
use memscope_core::Journal;
use memscope_core::journal::Receipt;
use memscope_protocol::observation::EventBatch;

use super::session::Updates;
use super::{ApiError, bearer};

/// Mount SDK reporting routes independently of browser session access.
pub(super) fn router(journal: Journal, updates: Updates) -> Router {
    Router::new()
        .route("/events", post(append))
        .route("/sdk/connect", post(connect_sdk))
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

/// Exchange a deployment token only for its approved SDK grants.
async fn connect_sdk(
    State(ingest): State<Ingest>,
    headers: HeaderMap,
) -> Result<impl IntoResponse, ApiError> {
    let connection = ingest.journal.connect_sdk(bearer(&headers)).await?;
    ingest.updates.notify();
    Ok(([(header::CACHE_CONTROL, "no-store")], Json(connection)))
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
