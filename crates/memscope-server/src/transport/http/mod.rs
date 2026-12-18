//! Loopback HTTP endpoints for the local Journal.
//!
//! Core owns source grants, query boundaries, and verification of evidence links.

mod checks;
mod ingest;
mod reads;
mod session;

use std::convert::Infallible;
use std::net::SocketAddr;
use std::time::Duration;

use axum::extract::{DefaultBodyLimit, FromRequestParts, State};
use axum::http::{HeaderValue, StatusCode, header, request::Parts};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use memscope_core::{Error, Journal};

use super::credential;
use session::{BrowserAccess, Updates};

/// Only the supplied credential crosses into a handler. A missing or malformed
/// value stays empty so that each Core operation verifies its own grant.
struct Bearer(Option<HeaderValue>);

impl Bearer {
    /// Borrow the original credential without formatting it or cloning request headers.
    fn token(&self) -> &str {
        self.0.as_ref().and_then(credential).unwrap_or_default()
    }
}

impl<S: Send + Sync> FromRequestParts<S> for Bearer {
    type Rejection = Infallible;

    /// Browser reads may already have a session header. Ingest never does.
    async fn from_request_parts(parts: &mut Parts, _: &S) -> Result<Self, Infallible> {
        Ok(Self(parts.headers.get(header::AUTHORIZATION).cloned()))
    }
}

/// Mount the Journal endpoints below `/v1` with a shared incoming body limit.
///
/// Health is public on loopback. The read and ingest paths pass their respective
/// credentials to Core.
///
/// # Errors
/// Rejects an operator credential that cannot be represented in an HTTP header.
pub(super) fn router(
    journal: Journal,
    address: SocketAddr,
    operator_token: &str,
) -> Result<(Router, Updates), header::InvalidHeaderValue> {
    let access = BrowserAccess::new(address, operator_token)?;
    let updates = access.updates.clone();
    let router = Router::new()
        .route("/health", get(health))
        .with_state(journal.clone())
        .merge(ingest::router(journal.clone(), access.updates.clone()))
        .merge(reads::router(journal.clone(), access.clone()))
        .merge(checks::router(journal.clone(), access.clone()))
        .merge(session::router(journal, access))
        .fallback(|| async { StatusCode::NOT_FOUND })
        .layer(DefaultBodyLimit::max(64 * 1024));
    Ok((router, updates))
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
