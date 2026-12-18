//! HTTP reads of authorized, retained Journal evidence.

use axum::extract::rejection::{JsonRejection, QueryRejection};
use axum::extract::{DefaultBodyLimit, Path, Query, State};
use axum::http::HeaderMap;
use axum::middleware;
use axum::routing::{get, post};
use axum::{Json, Router};
use memscope_core::evidence::{ContentChunk, EventPage, JournalEvent};
use memscope_core::evidence::{MemoryUsePage, RunEvidence};
use memscope_core::memory::{ObservedHead, ObservedVersion};
use memscope_core::{Error, Journal};
use memscope_protocol::check::CheckResult;
use memscope_protocol::coverage::{CaptureCoverage, CaptureCoverageQuery};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::evidence::{
    ContentField, JournalPosition, MemorySearch, MemorySearchResults,
};
use memscope_protocol::experiment::FindingExperiments;
use memscope_protocol::finding::{FindingDetail, FindingEvidence};
use memscope_protocol::finding::{FindingInbox, FindingMemoryUse, FindingRef};
use memscope_protocol::investigation::InvestigationPreview;
use serde::Deserialize;

use super::session::{self, BrowserAccess};
use super::{ApiError, bearer};

/// Mount evidence queries with the browser session and Core read boundary.
pub(super) fn router(journal: Journal, access: BrowserAccess) -> Router {
    Router::new()
        .route("/settings", get(settings))
        .route("/operations", get(operations))
        .route("/checks/pending", get(pending_checks))
        .route("/checks/{check_id}", get(check_result))
        .route("/findings", get(findings))
        .route("/findings/{id}/{revision}", get(finding))
        .route("/findings/{id}/{revision}/evidence", get(finding_evidence))
        .route(
            "/findings/{id}/{revision}/investigation",
            get(investigation),
        )
        .route(
            "/findings/{id}/{revision}/memory-use",
            get(finding_memory_use),
        )
        .route(
            "/findings/{id}/{revision}/experiments",
            get(finding_experiments),
        )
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
            access,
            session::authorize_browser_read,
        ))
        .with_state(journal)
}

/// Open active work without preliminary privilege to read any attached body.
async fn pending_checks(
    State(journal): State<Journal>,
    headers: HeaderMap,
) -> Result<Json<memscope_protocol::operations::ReviewQueue>, ApiError> {
    Ok(Json(journal.pending_checks(bearer(&headers)).await?))
}

/// Return only authorized, aggregate work and usage without raw evidence.
async fn operations(
    State(journal): State<Journal>,
    headers: HeaderMap,
) -> Result<Json<memscope_protocol::operations::Operations>, ApiError> {
    Ok(Json(journal.operations(bearer(&headers)).await?))
}

/// Report which workflows this server actually exposes to the Workbench.
///
/// Read availability is a deployment capability. It does not claim capture
/// completeness for a particular source, memory, or run.
async fn settings(
    State(journal): State<Journal>,
    headers: HeaderMap,
) -> Result<Json<serde_json::Value>, ApiError> {
    let sources = journal.registered_sources(bearer(&headers)).await?;
    Ok(Json(serde_json::json!({
        "capture_sources": sources,
        "observations": "available",
        "findings": "available",
        "checks": "available",
        "experiments": "available",
        "analyst": "unavailable",
        "apply": "unavailable",
    })))
}

/// List public violations through the same current authority as CheckResult.
async fn findings(
    State(journal): State<Journal>,
    headers: HeaderMap,
    Query(subject): Query<FindingFilter>,
) -> Result<Json<FindingInbox>, ApiError> {
    let token = bearer(&headers);
    let findings = match (subject.source_id, subject.event_id) {
        (Some(source_id), Some(event_id)) => {
            journal
                .findings_for_subject(
                    token,
                    &EventRef {
                        source_id,
                        event_id,
                    },
                )
                .await?
        }
        (None, None) => journal.findings(token).await?,
        _ => return Err(Error::InvalidEvidenceRequest.into()),
    };
    Ok(Json(findings))
}

/// Both identifiers are required to select an observation for exact Finding links.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct FindingFilter {
    source_id: Option<String>,
    event_id: Option<String>,
}

/// Resolve a specific Finding revision without replacing it with a newer check.
async fn finding(
    State(journal): State<Journal>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<FindingDetail>, ApiError> {
    Ok(Json(
        journal.finding(bearer(&headers), &id, &revision).await?,
    ))
}

/// Read the approved review's exact highlights with their original context.
async fn finding_evidence(
    State(journal): State<Journal>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<Option<FindingEvidence>>, ApiError> {
    Ok(Json(
        journal
            .finding_evidence(bearer(&headers), &id, &revision)
            .await?,
    ))
}

/// Preview the approved initial evidence without starting any investigation.
async fn investigation(
    State(journal): State<Journal>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<Option<InvestigationPreview>>, ApiError> {
    Ok(Json(
        journal
            .preview_investigation(bearer(&headers), &FindingRef { id, revision })
            .await?,
    ))
}

/// Read the verified model-request link under the Workbench operator's grant.
async fn finding_memory_use(
    State(journal): State<Journal>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<Option<FindingMemoryUse>>, ApiError> {
    Ok(Json(
        journal
            .finding_memory_use(bearer(&headers), &id, &revision)
            .await?,
    ))
}

/// List only explicitly published comparisons under an exact authorized Finding.
async fn finding_experiments(
    State(journal): State<Journal>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<FindingExperiments>, ApiError> {
    Ok(Json(
        journal
            .finding_experiments(bearer(&headers), &id, &revision)
            .await?,
    ))
}

/// Read an exact Selected result through the current Journal read grant.
async fn check_result(
    State(journal): State<Journal>,
    Path(check_id): Path<String>,
    headers: HeaderMap,
) -> Result<Json<CheckResult>, ApiError> {
    Ok(Json(
        journal.check_result(bearer(&headers), &check_id).await?,
    ))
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
    headers: HeaderMap,
    Path((source, id)): Path<(String, String)>,
    options: Result<Query<RunOptions>, QueryRejection>,
) -> Result<Json<RunEvidence>, ApiError> {
    let token = bearer(&headers);
    journal.authorize_read(token)?;
    let Query(options) = options.map_err(|_| Error::InvalidPageQuery)?;
    Ok(Json(
        journal.run_at(token, &source, &id, options.through).await?,
    ))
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
