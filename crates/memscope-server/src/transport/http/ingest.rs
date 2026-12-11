//! HTTP ingest restricted to the source's reporting credential.

use axum::extract::State;
use axum::http::HeaderMap;
use axum::routing::post;
use axum::{Json, Router};
use memscope_core::{Journal, Receipt};
use memscope_protocol::EventBatch;

use super::session::Updates;
use super::{ApiError, bearer};

/// Mount the observation write route independently of browser session access.
pub(super) fn router(journal: Journal, updates: Updates) -> Router {
    Router::new()
        .route("/events", post(append))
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
