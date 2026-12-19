//! Resolve operator requests from the HTTP method and the current browser session.

use axum::extract::FromRequestParts;
use axum::http::{HeaderValue, StatusCode, request::Parts};
use memscope_core::Journal;

use super::super::credential;
use super::super::session::{BrowserAccess, Updates};
use super::HttpCheckError;

/// Shared state for operator routes. Only this extractor needs the session registry.
#[derive(Clone)]
pub(super) struct Checks {
    /// Core still checks the resolved credential for every operation.
    pub(super) journal: Journal,
    /// Validates the caller origin and the current session's request token.
    pub(super) access: BrowserAccess,
}

/// A single Workbench request. No owner credentials or write capability are implied.
pub(super) struct Operator {
    /// Journal serving this request.
    pub(super) journal: Journal,
    /// Notify readers after a successful change.
    pub(super) updates: Updates,
    /// Either an explicit header or the grant associated with the session.
    header: HeaderValue,
    /// A browser write also passed same-origin and session CSRF checks.
    pub(super) browser: bool,
}

impl Operator {
    /// Pass malformed credentials to Core as an empty token.
    pub(super) fn token(&self) -> &str {
        credential(&self.header).unwrap_or_default()
    }
}

impl FromRequestParts<Checks> for Operator {
    type Rejection = HttpCheckError;

    /// Derive the required browser checks from the request itself. A route
    /// cannot opt out by passing a read flag to a shared mutation handler.
    async fn from_request_parts(
        parts: &mut Parts,
        state: &Checks,
    ) -> Result<Self, Self::Rejection> {
        let header = state.access.credential(parts).map_err(|status| {
            let code = if status == StatusCode::UNAUTHORIZED {
                "unauthorized"
            } else {
                "invalid_origin_or_csrf"
            };
            HttpCheckError(status, code)
        })?;
        Ok(Self {
            journal: state.journal.clone(),
            updates: state.access.updates.clone(),
            header: header.clone(),
            browser: !parts
                .headers
                .contains_key(axum::http::header::AUTHORIZATION),
        })
    }
}
