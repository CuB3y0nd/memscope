//! Loopback HTTP transport for the local Journal workbench.

use std::time::Duration;

use axum::extract::rejection::QueryRejection;
use axum::extract::{DefaultBodyLimit, Path, Query, State};
use axum::http::{HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use memscope_core::{
    Error, EventPage, Journal, JournalEvent, MemoryUse, MemoryUsePage, ObservedHead,
    ObservedVersion, Receipt, RunEvidence,
};
use memscope_protocol::EventBatch;
use serde::Deserialize;

use super::bearer;

/// Mount the Journal's JSON endpoints and bound incoming request bodies.
pub(super) fn router(journal: Journal) -> Router {
    Router::new()
        .route("/health", get(health))
        .route("/events", get(events).post(append))
        .route("/events/page", get(event_page))
        .route("/events/{source_id}/{event_id}", get(event))
        .route("/runs/{source_id}/{run_id}", get(run))
        .route("/memories", get(versions))
        .route("/memory-versions/{version_id}", get(version))
        .route("/memory-versions/{version_id}/head", get(observed_head))
        .route("/memory-versions/{version_id}/uses", get(memory_uses))
        .route(
            "/memory-versions/{version_id}/uses/page",
            get(memory_use_page),
        )
        .fallback(|| async { StatusCode::NOT_FOUND })
        .layer(DefaultBodyLimit::max(64 * 1024))
        .with_state(journal)
}

/// Map Core errors to stable HTTP status and error codes without exposing storage details.
struct ApiError(Error);

impl From<Error> for ApiError {
    fn from(error: Error) -> Self {
        Self(error)
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let (status, code) = match self.0 {
            Error::Unauthorized => (StatusCode::UNAUTHORIZED, "unauthorized"),
            Error::InvalidSource | Error::SourceMismatch => {
                (StatusCode::SERVICE_UNAVAILABLE, "invalid_source")
            }
            Error::InvalidBatch => (StatusCode::BAD_REQUEST, "invalid_batch"),
            Error::InvalidPageSize => (StatusCode::BAD_REQUEST, "invalid_page_size"),
            Error::InvalidPageQuery => (StatusCode::BAD_REQUEST, "invalid_page_query"),
            Error::InvalidCursor => (StatusCode::BAD_REQUEST, "invalid_cursor"),
            Error::Conflict => (StatusCode::CONFLICT, "event_conflict"),
            Error::NotFound => (StatusCode::NOT_FOUND, "not_found"),
            Error::Storage(_) | Error::Migration(_) | Error::Json(_) => {
                (StatusCode::SERVICE_UNAVAILABLE, "journal_unavailable")
            }
        };
        (status, Json(serde_json::json!({"error": code}))).into_response()
    }
}

/// Report Journal readiness with a one-second storage check.
async fn health(State(journal): State<Journal>) -> (StatusCode, Json<serde_json::Value>) {
    match tokio::time::timeout(Duration::from_secs(1), journal.check_storage()).await {
        Ok(Ok(())) => (StatusCode::OK, Json(serde_json::json!({"status": "ok"}))),
        _ => (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(serde_json::json!({"status": "unavailable"})),
        ),
    }
}

/// Submit a bounded batch to Core under the reporting source's ingest credential.
async fn append(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Json(batch): Json<EventBatch>,
) -> Result<Json<Vec<Receipt>>, ApiError> {
    Ok(Json(journal.append(bearer(&headers), batch).await?))
}

async fn events(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Query(options): Query<EventOptions>,
) -> Result<Json<Vec<JournalEvent>>, ApiError> {
    Ok(Json(
        journal
            .events(bearer(&headers), None, options.include_runs)
            .await?,
    ))
}

#[derive(Deserialize)]
struct EventOptions {
    #[serde(default)]
    include_runs: bool,
}

#[derive(Deserialize)]
struct EventPageOptions {
    #[serde(default)]
    include_runs: bool,
    limit: Option<u8>,
    after: Option<String>,
}

/// Continue the timeline within the Journal boundary bound to the first page.
async fn event_page(
    State(journal): State<Journal>,
    headers: HeaderMap,
    options: Result<Query<EventPageOptions>, QueryRejection>,
) -> Result<Json<EventPage>, ApiError> {
    let Query(options) = options.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(
        journal
            .event_page(
                bearer(&headers),
                options.include_runs,
                options.limit,
                options.after.as_deref(),
            )
            .await?,
    ))
}

async fn event(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path((source, id)): Path<(String, String)>,
    Query(options): Query<EventOptions>,
) -> Result<Json<JournalEvent>, ApiError> {
    journal
        .events(bearer(&headers), Some((&source, &id)), options.include_runs)
        .await?
        .into_iter()
        .next()
        .map(Json)
        .ok_or(Error::NotFound.into())
}

async fn run(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path((source, id)): Path<(String, String)>,
) -> Result<Json<RunEvidence>, ApiError> {
    Ok(Json(journal.run(bearer(&headers), &source, &id).await?))
}

async fn versions(
    State(journal): State<Journal>,
    headers: HeaderMap,
) -> Result<Json<Vec<ObservedVersion>>, ApiError> {
    Ok(Json(journal.versions(bearer(&headers)).await?))
}

async fn version(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path(id): Path<String>,
) -> Result<Json<ObservedVersion>, ApiError> {
    Ok(Json(journal.version(bearer(&headers), &id).await?))
}

async fn memory_uses(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path(id): Path<String>,
) -> Result<Json<Vec<MemoryUse>>, ApiError> {
    Ok(Json(journal.memory_uses(bearer(&headers), &id).await?))
}

/// Return the evidenced state for a record, including when the Journal is uncertain.
async fn observed_head(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path(id): Path<String>,
) -> Result<Json<ObservedHead>, ApiError> {
    Ok(Json(journal.observed_head(bearer(&headers), &id).await?))
}

#[derive(Deserialize)]
struct PageOptions {
    limit: Option<u8>,
    after: Option<String>,
}

async fn memory_use_page(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path(id): Path<String>,
    options: Result<Query<PageOptions>, QueryRejection>,
) -> Result<Json<MemoryUsePage>, ApiError> {
    let Query(options) = options.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(
        journal
            .memory_use_page(
                bearer(&headers),
                &id,
                options.limit,
                options.after.as_deref(),
            )
            .await?,
    ))
}
