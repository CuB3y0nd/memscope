//! Timeline, task runs and the underlying recorded content.

use axum::extract::rejection::QueryRejection;
use axum::extract::{Path, Query, State};
use axum::routing::get;
use axum::{Json, Router};
use memscope_core::evidence::{
    ContentChunk, EventFilter, EventPage, JournalEvent, RunEvidence, TaskList,
};
use memscope_core::{Error, Journal};
use memscope_protocol::coverage::{CaptureCoverage, CaptureCoverageQuery};
use memscope_protocol::evidence::{ContentField, JournalPosition};
use serde::Deserialize;

use super::{ApiError, Bearer};

/// Mount activity reads under the common browser and Journal policy.
pub(super) fn routes() -> Router<Journal> {
    Router::new()
        .route("/sources/{source_id}/coverage", get(capture_coverage))
        .route("/events", get(event_page))
        .route("/tasks", get(task_list))
        .route("/events/{source_id}/{event_id}", get(event))
        .route(
            "/events/{source_id}/{event_id}/content/{field}/{index}",
            get(content),
        )
        .route("/runs/{source_id}/{run_id}", get(run))
}

/// Read producer delivery evidence at an optional fixed Journal cut.
async fn capture_coverage(
    State(journal): State<Journal>,
    Path(source_id): Path<String>,
    bearer: Bearer,
    options: Result<Query<CaptureCoverageQuery>, QueryRejection>,
) -> Result<Json<CaptureCoverage>, ApiError> {
    let Query(options) = options.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(
        journal
            .capture_coverage(bearer.token(), &source_id, options)
            .await?,
    ))
}

/// Timeline filter and continuation parameters for a paged read.
#[derive(Deserialize)]
struct EventPageOptions {
    /// Use the same filter on every page of the query. Defaults to false.
    #[serde(default)]
    include_runs: bool,
    /// Retain state observations unless the caller selects operational activity.
    include_snapshots: Option<bool>,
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
    bearer: Bearer,
    options: Result<Query<EventPageOptions>, QueryRejection>,
) -> Result<Json<EventPage>, ApiError> {
    let Query(options) = options.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(
        journal
            .event_page(
                bearer.token(),
                EventFilter {
                    include_runs: options.include_runs,
                    include_snapshots: options.include_snapshots.unwrap_or(true),
                },
                options.limit,
                options.after.as_deref(),
            )
            .await?,
    ))
}

/// List recent observed starts independently of Activity pagination.
async fn task_list(
    State(journal): State<Journal>,
    bearer: Bearer,
) -> Result<Json<TaskList>, ApiError> {
    Ok(Json(journal.task_list(bearer.token()).await?))
}

/// Resolve an immutable event by its reporting source and exact event ID.
/// A list filter never changes availability of this event.
async fn event(
    State(journal): State<Journal>,
    bearer: Bearer,
    Path((source, id)): Path<(String, String)>,
) -> Result<Json<JournalEvent>, ApiError> {
    Ok(Json(journal.event(bearer.token(), &source, &id).await?))
}

/// Read one authorized chunk from a specific event field, in capture order.
/// The caller supplies the parent source and event. A chunk that has not
/// arrived returns HTTP 404 and leaves the event's coverage partial.
async fn content(
    State(journal): State<Journal>,
    bearer: Bearer,
    Path((source, event, field, index)): Path<(String, String, ContentField, u32)>,
) -> Result<Json<ContentChunk>, ApiError> {
    Ok(Json(
        journal
            .content_chunk(bearer.token(), &source, &event, field, index)
            .await?,
    ))
}

/// Select a fixed Journal boundary for one run read.
#[derive(Deserialize)]
struct RunOptions {
    /// Inclusive observation and report cutoff. Omit to read the current boundary.
    through: Option<JournalPosition>,
}

/// Return task observations, resolved links, and capture coverage for one run.
///
/// The path identifies the run in its Execution Hook source. The query can
/// replay the observation and report boundary from an earlier authorized read.
/// Content availability for visible events reflects the current read snapshot.
async fn run(
    State(journal): State<Journal>,
    bearer: Bearer,
    Path((source, id)): Path<(String, String)>,
    options: Result<Query<RunOptions>, QueryRejection>,
) -> Result<Json<RunEvidence>, ApiError> {
    let token = bearer.token();
    journal.authorize_read(token)?;
    let Query(options) = options.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(
        journal.run_at(token, &source, &id, options.through).await?,
    ))
}
