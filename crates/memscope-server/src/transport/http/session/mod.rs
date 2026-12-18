//! Same-origin Workbench access to the loopback Journal.
//!
//! The local operator exchanges the Workbench credential for a revocable
//! session. Ingest and MCP authenticate independently of browser sessions.

mod updates;

pub(super) use updates::Updates;

use std::collections::{HashMap, hash_map::Entry};
use std::net::SocketAddr;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use axum::extract::{DefaultBodyLimit, Request, State};
use axum::http::{HeaderMap, HeaderValue, Method, StatusCode, header, request::Parts};
use axum::middleware::Next;
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use memscope_core::Journal;
use serde::{Deserialize, Serialize};
use serde_json::json;
use subtle::ConstantTimeEq;
use uuid::Uuid;

/// Host-only Workbench session cookie, scoped to the local HTTP API.
const COOKIE: &str = "memscope_session";
/// Bound the number of authenticated browsers on the single local server.
const MAX_SESSIONS: usize = 128;
/// Maximum duration of one local Workbench login.
const LIFETIME: Duration = Duration::from_secs(12 * 60 * 60);

/// HTTP-only session store for one listener.
#[derive(Clone)]
pub(super) struct BrowserAccess {
    /// Fixed hosts accepted by the loopback listener.
    hosts: [String; 2],
    /// Allowed browser origins corresponding to the listener hosts.
    origins: [String; 2],
    /// Operator credential resolved server-side from authenticated sessions.
    operator: HeaderValue,
    /// Server-side session state is lost on restart and revoked on logout.
    sessions: Arc<Mutex<HashMap<Uuid, Session>>>,
    /// Shared invalidation feed for this listener.
    pub(super) updates: Updates,
}

/// Browser-visible session metadata, distinct from its secret cookie.
#[derive(Clone, Serialize)]
struct Session {
    /// Non-secret cache boundary identifier.
    id: Uuid,
    /// Request token required for browser POSTs and logout.
    csrf_token: Uuid,
    /// Monotonic cutoff on this listener.
    #[serde(skip)]
    expires: Instant,
}

/// Journal authorization and session state required by the session API.
#[derive(Clone)]
struct SessionApi {
    /// Core verifies the supplied operator credential.
    journal: Journal,
    /// Local origin and session store.
    access: BrowserAccess,
}

/// Credential exchange request accepted only from the Workbench origin.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Login {
    /// Local operator credential used for the exchange.
    token: String,
}

/// Return one stable API error without reflecting credentials or headers.
fn rejected(status: StatusCode, error: &'static str) -> Response {
    (status, Json(json!({ "error": error }))).into_response()
}

impl BrowserAccess {
    /// Create listener-bound access with an already validated deployment credential.
    ///
    /// # Errors
    ///
    /// Rejects a credential that cannot be represented in an HTTP header.
    pub(super) fn new(
        address: SocketAddr,
        operator_token: &str,
    ) -> Result<Self, header::InvalidHeaderValue> {
        let hosts = [address.to_string(), format!("localhost:{}", address.port())];
        let origins = hosts.clone().map(|host| format!("http://{host}"));
        let mut operator = HeaderValue::from_str(&format!("Bearer {operator_token}"))?;
        operator.set_sensitive(true);
        Ok(Self {
            hosts,
            origins,
            operator,
            sessions: Arc::new(Mutex::new(HashMap::new())),
            updates: Updates::new(),
        })
    }

    /// Match the request's exact Host and, for writes, require its same Origin.
    fn same_origin(&self, headers: &HeaderMap, origin_required: bool) -> bool {
        let Some(host) = headers
            .get(header::HOST)
            .and_then(|value| value.to_str().ok())
        else {
            return false;
        };
        let Some(index) = self
            .hosts
            .iter()
            .position(|allowed| allowed.eq_ignore_ascii_case(host))
        else {
            return false;
        };
        match headers.get(header::ORIGIN) {
            Some(value) => value.as_bytes() == self.origins[index].as_bytes(),
            None => !origin_required,
        }
    }

    /// Retrieve an active session without granting access after its cutoff.
    fn current(&self, cookie: Uuid, now: Instant) -> Option<Session> {
        let mut sessions = self.sessions.lock().ok()?;
        match sessions.entry(cookie) {
            Entry::Occupied(entry) if entry.get().expires > now => Some(entry.get().clone()),
            Entry::Occupied(entry) => {
                entry.remove();
                None
            }
            Entry::Vacant(_) => None,
        }
    }

    /// Issue a new session and replace a previous browser session on success.
    fn issue(&self, previous: Option<Uuid>, now: Instant) -> Option<(Uuid, Session)> {
        let mut sessions = self.sessions.lock().ok()?;
        sessions.retain(|_, session| session.expires > now);
        if let Some(previous) = previous {
            sessions.remove(&previous);
        }
        if sessions.len() >= MAX_SESSIONS {
            return None;
        }
        let session = Session {
            id: Uuid::new_v4(),
            csrf_token: Uuid::new_v4(),
            expires: now + LIFETIME,
        };
        let cookie = Uuid::new_v4();
        sessions.insert(cookie, session.clone());
        if previous.is_some() {
            self.updates.notify();
        }
        Some((cookie, session))
    }

    /// Recheck expiration and the CSRF secret under the session lock, then revoke.
    fn revoke(&self, cookie: Uuid, csrf: Uuid, now: Instant) -> bool {
        let Ok(mut sessions) = self.sessions.lock() else {
            return false;
        };
        match sessions.entry(cookie) {
            Entry::Occupied(entry)
                if entry.get().expires > now
                    && bool::from(entry.get().csrf_token.as_bytes().ct_eq(csrf.as_bytes())) =>
            {
                entry.remove();
                self.updates.notify();
                true
            }
            _ => false,
        }
    }
    /// Resolve the trusted local operator's credential for Core verification.
    ///
    /// Browser POSTs require the allowed Origin and current session's CSRF
    /// secret. An explicit bearer request supplies its own credential.
    pub(super) fn credential<'a>(
        &'a self,
        parts: &'a Parts,
    ) -> Result<&'a HeaderValue, StatusCode> {
        let headers = &parts.headers;
        let write = !matches!(parts.method, Method::GET | Method::HEAD);
        if let Some(bearer) = headers.get(header::AUTHORIZATION) {
            return self
                .same_origin(headers, false)
                .then_some(bearer)
                .ok_or(StatusCode::FORBIDDEN);
        }
        if !self.same_origin(headers, write) {
            return Err(StatusCode::FORBIDDEN);
        }
        let session = session_cookie(headers)
            .and_then(|id| self.current(id, Instant::now()))
            .ok_or(StatusCode::UNAUTHORIZED)?;
        if write
            && !headers
                .get("x-csrf-token")
                .and_then(|value| value.to_str().ok())
                .and_then(|value| Uuid::parse_str(value).ok())
                .is_some_and(|token| {
                    bool::from(token.as_bytes().ct_eq(session.csrf_token.as_bytes()))
                })
        {
            return Err(StatusCode::FORBIDDEN);
        }
        Ok(&self.operator)
    }
}

/// Accept exactly one canonical session cookie, ignoring other cookie names.
fn session_cookie(headers: &HeaderMap) -> Option<Uuid> {
    let mut secret = None;
    for header in headers.get_all(header::COOKIE) {
        for pair in header.to_str().ok()?.split(';') {
            let Some((name, value)) = pair.trim().split_once('=') else {
                continue;
            };
            if name == COOKIE {
                if secret.is_some() {
                    return None;
                }
                secret = Some(Uuid::parse_str(value).ok()?);
            }
        }
    }
    secret
}

/// Convert a valid browser session into read authorization for the shared Core.
///
/// This middleware is mounted only on read methods. Any supplied bearer keeps
/// its existing Core authentication semantics, including when it is invalid.
pub(super) async fn authorize_browser_read(
    State(access): State<BrowserAccess>,
    mut request: Request,
    next: Next,
) -> Response {
    let headers = request.headers();
    if !headers.contains_key(header::AUTHORIZATION)
        && access.same_origin(headers, false)
        && session_cookie(headers)
            .and_then(|cookie| access.current(cookie, Instant::now()))
            .is_some()
    {
        request
            .headers_mut()
            .insert(header::AUTHORIZATION, access.operator.clone());
    }
    next.run(request).await
}

/// Mount the bounded credential exchange, session status, and logout endpoints.
pub(super) fn router(journal: Journal, access: BrowserAccess) -> Router {
    Router::new()
        .route("/session", get(session_status).post(login).delete(logout))
        .route("/updates", get(updates::subscribe))
        .layer(DefaultBodyLimit::max(1024))
        .with_state(SessionApi { journal, access })
}

/// Return the active session's non-cookie metadata to the same-origin page.
async fn session_status(State(api): State<SessionApi>, headers: HeaderMap) -> Response {
    if api.access.same_origin(&headers, false)
        && let Some(session) =
            session_cookie(&headers).and_then(|cookie| api.access.current(cookie, Instant::now()))
    {
        return Json(session).into_response();
    }
    rejected(StatusCode::UNAUTHORIZED, "unauthorized")
}

/// Exchange a verified operator credential for an opaque HttpOnly session.
async fn login(
    State(api): State<SessionApi>,
    headers: HeaderMap,
    Json(request): Json<Login>,
) -> Response {
    if !api.access.same_origin(&headers, true) {
        return rejected(StatusCode::FORBIDDEN, "invalid_origin");
    }
    if api.journal.authorize_read(&request.token).is_err() {
        return rejected(StatusCode::UNAUTHORIZED, "unauthorized");
    }
    let Some((cookie, session)) = api.access.issue(session_cookie(&headers), Instant::now()) else {
        return rejected(StatusCode::SERVICE_UNAVAILABLE, "session_capacity");
    };
    let cookie = format!(
        "{COOKIE}={cookie}; Path=/v1; HttpOnly; SameSite=Strict; Max-Age={}",
        LIFETIME.as_secs()
    );
    ([(header::SET_COOKIE, cookie)], Json(session)).into_response()
}

/// Revoke a current session only on an authenticated same-origin request.
async fn logout(State(api): State<SessionApi>, headers: HeaderMap) -> Response {
    if !api.access.same_origin(&headers, true) {
        return rejected(StatusCode::FORBIDDEN, "invalid_origin");
    }
    let Some(cookie) = session_cookie(&headers) else {
        return rejected(StatusCode::UNAUTHORIZED, "unauthorized");
    };
    let csrf = headers
        .get("x-csrf-token")
        .and_then(|value| value.to_str().ok())
        .and_then(|value| Uuid::parse_str(value).ok());
    if !csrf.is_some_and(|csrf| api.access.revoke(cookie, csrf, Instant::now())) {
        return rejected(StatusCode::FORBIDDEN, "invalid_session_csrf");
    }
    (
        StatusCode::NO_CONTENT,
        [(
            header::SET_COOKIE,
            "memscope_session=; Path=/v1; HttpOnly; SameSite=Strict; Max-Age=0",
        )],
    )
        .into_response()
}
