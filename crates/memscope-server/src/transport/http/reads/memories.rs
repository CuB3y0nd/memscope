//! Search and inspect retained versions, observed heads and verified uses.

use axum::extract::DefaultBodyLimit;
use axum::extract::rejection::{JsonRejection, QueryRejection};
use axum::extract::{Path, Query, State};
use axum::routing::{get, post};
use axum::{Json, Router};
use memscope_core::evidence::MemoryUsePage;
use memscope_core::memory::{ObservedHead, ObservedVersion, VersionLineage};
use memscope_core::{Error, Journal};
use memscope_protocol::evidence::{JournalPosition, MemorySearch, MemorySearchResults};
use memscope_protocol::inspection::{MemoryHistoryPage, MemoryHistoryRequest};
use serde::Deserialize;

use super::{ApiError, Bearer};

/// Mount memories reads under the common browser and Journal policy.
pub(super) fn routes() -> Router<Journal> {
    Router::new()
        .route(
            "/memories/search",
            post(search_memories).layer(DefaultBodyLimit::max(2 * 1024)),
        )
        .route(
            "/memory-versions/history/page",
            post(memory_history).layer(DefaultBodyLimit::max(16 * 1024)),
        )
        .route("/memory-versions/{version_id}", get(version))
        .route("/memory-versions/{version_id}/head", get(observed_head))
        .route("/memory-versions/{version_id}/lineage", get(lineage))
        .route("/memory-versions/{version_id}/uses", get(memory_use_page))
}

/// Search retained memory text from an authorized JSON request.
async fn search_memories(
    State(journal): State<Journal>,
    bearer: Bearer,
    body: Result<Json<MemorySearch>, JsonRejection>,
) -> Result<Json<MemorySearchResults>, ApiError> {
    let token = bearer.token();
    journal.authorize_read(token)?;
    let Json(search) = body.map_err(|_| Error::InvalidSearchQuery)?;
    Ok(Json(journal.search_versions(token, &search.query).await?))
}

/// Page observed versions for one complete native key at a fixed boundary.
async fn memory_history(
    State(journal): State<Journal>,
    bearer: Bearer,
    body: Result<Json<MemoryHistoryRequest>, JsonRejection>,
) -> Result<Json<MemoryHistoryPage>, ApiError> {
    let token = bearer.token();
    journal.authorize_read(token)?;
    let Json(request) = body.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(journal.memory_history_page(token, request).await?))
}

/// Read the exact captured version and its original evidence reference.
///
/// The path uses the Journal version ID. Later observations of the same native
/// record leave this response's historical text and capture reference intact.
async fn version(
    State(journal): State<Journal>,
    bearer: Bearer,
    Path(id): Path<String>,
) -> Result<Json<ObservedVersion>, ApiError> {
    Ok(Json(journal.version(bearer.token(), &id).await?))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct LineageOptions {
    through: Option<JournalPosition>,
    maximum_hops: Option<u8>,
}

async fn lineage(
    State(journal): State<Journal>,
    bearer: Bearer,
    Path(id): Path<String>,
    options: Result<Query<LineageOptions>, QueryRejection>,
) -> Result<Json<VersionLineage>, ApiError> {
    let Query(options) = options.map_err(|_| Error::InvalidEvidenceRequest)?;
    Ok(Json(
        journal
            .version_lineage(
                bearer.token(),
                &id,
                None,
                options.through,
                options.maximum_hops,
            )
            .await?,
    ))
}

/// Report what the Journal can establish about the native record's current state.
///
/// The path identifies an observed version of the record. A known version
/// with insufficient evidence returns `unknown` and the available evidence
/// links. A missing version produces a not-found response.
async fn observed_head(
    State(journal): State<Journal>,
    bearer: Bearer,
    Path(id): Path<String>,
) -> Result<Json<ObservedHead>, ApiError> {
    Ok(Json(journal.observed_head(bearer.token(), &id).await?))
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
    bearer: Bearer,
    Path(id): Path<String>,
    options: Result<Query<PageOptions>, QueryRejection>,
) -> Result<Json<MemoryUsePage>, ApiError> {
    let Query(options) = options.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(
        journal
            .memory_use_page(bearer.token(), &id, options.limit, options.after.as_deref())
            .await?,
    ))
}
