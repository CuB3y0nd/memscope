//! Loopback HTTP endpoints for the local Journal.
//!
//! The handlers decode HTTP requests and map Core results to JSON. Core owns
//! the source grants, historical query boundaries, and verification of links
//! between observations. A query reads the Journal and its indexes.

use std::time::Duration;

use axum::extract::rejection::{JsonRejection, QueryRejection};
use axum::extract::{DefaultBodyLimit, Path, Query, State};
use axum::http::{HeaderMap, StatusCode};
use axum::middleware;
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use memscope_core::{
    ContentChunk, Error, EventPage, Journal, JournalEvent, MemoryUsePage, ObservedHead,
    ObservedVersion, Receipt, RunEvidence,
};
use memscope_protocol::{
    CaptureCoverage, CaptureCoverageQuery, ContentField, EventBatch, MemorySearch,
    MemorySearchResults,
};
use serde::Deserialize;

use super::bearer;
use super::session::{self, BrowserAccess, Updates};

/// Mount the Journal's JSON endpoints and bound incoming request bodies.
///
/// The server mounts this router below `/v1`. Health is available without a
/// credential on the loopback listener. Reads pass the Journal read credential to
/// Core, and appends pass the reporting source's ingest credential.
pub(super) fn router(journal: Journal, access: BrowserAccess) -> Router {
    let reads = Router::new()
        .route("/settings", get(settings))
        .route("/sources/{source_id}/coverage", get(capture_coverage))
        .route("/events", get(event_page))
        .route("/events/{source_id}/{event_id}", get(event))
        .route(
            "/events/{source_id}/{event_id}/content/{field}/{index}",
            get(content),
        )
        .route("/runs/{source_id}/{run_id}", get(run))
        .route(
            "/memories/search",
            post(search_memories).layer(DefaultBodyLimit::max(2 * 1024)),
        )
        .route("/memory-versions/{version_id}", get(version))
        .route("/memory-versions/{version_id}/head", get(observed_head))
        .route("/memory-versions/{version_id}/uses", get(memory_use_page))
        .route_layer(middleware::from_fn_with_state(
            access.clone(),
            session::authorize_browser_read,
        ))
        .with_state(journal.clone());
    Router::new()
        .route("/health", get(health))
        .with_state(journal.clone())
        .merge(
            Router::new()
                .route("/events", post(append))
                .with_state(Ingest {
                    journal: journal.clone(),
                    updates: access.updates.clone(),
                }),
        )
        .merge(reads)
        .merge(session::router(journal, access))
        .fallback(|| async { StatusCode::NOT_FOUND })
        .layer(DefaultBodyLimit::max(64 * 1024))
}

/// Map Core errors to stable HTTP status and error codes without exposing storage details.
///
/// Axum handles request extraction and body-limit failures. The paged handlers
/// translate malformed queries to the Journal's `invalid_page_query` response.
struct ApiError(Error);

impl From<Error> for ApiError {
    /// Carry the Core error to HTTP response conversion.
    fn from(error: Error) -> Self {
        Self(error)
    }
}

impl IntoResponse for ApiError {
    /// Return a status and machine-readable error code for the client.
    fn into_response(self) -> Response {
        let (status, code) = match self.0 {
            Error::Unauthorized => (StatusCode::UNAUTHORIZED, "unauthorized"),
            Error::InvalidSource | Error::SourceMismatch => {
                (StatusCode::SERVICE_UNAVAILABLE, "invalid_source")
            }
            Error::InvalidBatch => (StatusCode::BAD_REQUEST, "invalid_batch"),
            Error::InvalidPageSize => (StatusCode::BAD_REQUEST, "invalid_page_size"),
            Error::InvalidPageQuery => (StatusCode::BAD_REQUEST, "invalid_page_query"),
            Error::InvalidSearchQuery => (StatusCode::BAD_REQUEST, "invalid_search_query"),
            Error::InvalidEvidenceRequest => (StatusCode::BAD_REQUEST, "invalid_evidence_request"),
            Error::ContentBudgetExceeded => (StatusCode::BAD_REQUEST, "content_budget_exceeded"),
            Error::SearchTimedOut => (StatusCode::SERVICE_UNAVAILABLE, "search_timeout"),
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

/// Report whether the Journal can query PostgreSQL within one second.
///
/// Respond with HTTP 200 and `status: "ok"` on success. A failed or timed-out
/// storage check returns HTTP 503 with `status: "unavailable"`.
async fn health(State(journal): State<Journal>) -> (StatusCode, Json<serde_json::Value>) {
    match tokio::time::timeout(Duration::from_secs(1), journal.check_storage()).await {
        Ok(Ok(())) => (StatusCode::OK, Json(serde_json::json!({"status": "ok"}))),
        _ => (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(serde_json::json!({"status": "unavailable"})),
        ),
    }
}

/// Report which workflows this server actually exposes to the Workbench.
///
/// Read availability is a deployment capability. It does not claim capture
/// completeness for a particular source, memory, or run.
async fn settings(
    State(journal): State<Journal>,
    headers: HeaderMap,
) -> Result<Json<serde_json::Value>, ApiError> {
    let sources = journal.registered_sources(bearer(&headers))?;
    Ok(Json(serde_json::json!({
        "capture_sources": sources,
        "observations": "available",
        "findings": "unavailable",
        "rules": "unavailable",
        "experiments": "unavailable",
        "analyst": "unavailable",
        "apply": "unavailable",
    })))
}

/// Read producer delivery evidence at an optional fixed Journal cut.
async fn capture_coverage(
    State(journal): State<Journal>,
    Path(source_id): Path<String>,
    headers: HeaderMap,
    options: Result<Query<CaptureCoverageQuery>, QueryRejection>,
) -> Result<Json<CaptureCoverage>, ApiError> {
    let Query(options) = options.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(
        journal
            .capture_coverage(bearer(&headers), &source_id, options)
            .await?,
    ))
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

/// Timeline filter and continuation parameters for a paged read.
#[derive(Deserialize)]
struct EventPageOptions {
    /// Use the same filter on every page of the query. Defaults to false.
    #[serde(default)]
    include_runs: bool,
    /// Requested page size. Core defaults the first page to 20 and accepts 1 through 100.
    limit: Option<u8>,
    /// Previous page's opaque continuation token, when continuing a query.
    after: Option<String>,
}

/// Read a timeline page at the Journal position fixed by the first page.
///
/// The page and its resolved links use that same position. Clients use
/// `next_cursor` for additional rows with the original filter and page size.
///
/// # Errors
///
/// Malformed pagination arguments, invalid continuations, and changes to the
/// query bound to a continuation produce a bad request.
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

/// Resolve an immutable event by its reporting source and exact event ID.
/// A list filter never changes availability of this event.
async fn event(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path((source, id)): Path<(String, String)>,
) -> Result<Json<JournalEvent>, ApiError> {
    Ok(Json(journal.event(bearer(&headers), &source, &id).await?))
}

/// Read one authorized chunk from a specific event field, in capture order.
/// The caller supplies the parent source and event. A chunk that has not
/// arrived returns HTTP 404 and leaves the event's coverage partial.
async fn content(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path((source, event, field, index)): Path<(String, String, ContentField, u32)>,
) -> Result<Json<ContentChunk>, ApiError> {
    Ok(Json(
        journal
            .content_chunk(bearer(&headers), &source, &event, field, index)
            .await?,
    ))
}

/// Return the observed entry, scoped recall, submitted context, and termination for one run.
///
/// The path identifies the run in its Execution Hook source. The result
/// carries null for each missing observation. A
/// recorded termination describes the observed outcome of the task.
async fn run(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path((source, id)): Path<(String, String)>,
) -> Result<Json<RunEvidence>, ApiError> {
    Ok(Json(journal.run(bearer(&headers), &source, &id).await?))
}

/// Search retained memory text from an authorized JSON request.
async fn search_memories(
    State(journal): State<Journal>,
    headers: HeaderMap,
    body: Result<Json<MemorySearch>, JsonRejection>,
) -> Result<Json<MemorySearchResults>, ApiError> {
    let token = bearer(&headers);
    journal.authorize_read(token)?;
    let Json(search) = body.map_err(|_| Error::InvalidSearchQuery)?;
    Ok(Json(journal.search_versions(token, &search.query).await?))
}

/// Read the exact captured version and its original evidence reference.
///
/// The path uses the Journal version ID. Later observations of the same native
/// record leave this response's historical text and capture reference intact.
async fn version(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path(id): Path<String>,
) -> Result<Json<ObservedVersion>, ApiError> {
    Ok(Json(journal.version(bearer(&headers), &id).await?))
}

/// Report what the Journal can establish about the native record's current state.
///
/// The path identifies an observed version of the record. A known version
/// with insufficient evidence returns `unknown` and the available evidence
/// links. A missing version produces a not-found response.
async fn observed_head(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Path(id): Path<String>,
) -> Result<Json<ObservedHead>, ApiError> {
    Ok(Json(journal.observed_head(bearer(&headers), &id).await?))
}

/// Pagination parameters for verified uses of an exact memory version.
#[derive(Deserialize)]
struct PageOptions {
    /// Requested page size. Core defaults the first page to 20 and accepts 1 through 100.
    limit: Option<u8>,
    /// Previous page's opaque continuation token, when continuing a query.
    after: Option<String>,
}

/// Read verified uses within the same Journal boundary across pages.
///
/// Use the returned cursor with the same version ID. Evidence that arrives
/// after the first page's boundary becomes visible on a fresh read.
///
/// # Errors
///
/// Malformed pagination arguments and mismatched continuations produce a bad
/// request. A missing version or a version outside the query boundary returns
/// HTTP 404.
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
