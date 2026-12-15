//! Authenticated invalidation signals for connected Workbench clients.

use std::convert::Infallible;
use std::sync::Arc;
use std::time::Instant;

use axum::extract::State;
use axum::http::{HeaderMap, StatusCode};
use axum::response::sse::{Event, KeepAlive, Sse};
use axum::response::{IntoResponse, Response};
use futures_util::stream;
use tokio::sync::{OwnedSemaphorePermit, Semaphore, watch};
use uuid::Uuid;

use super::{BrowserAccess, MAX_SESSIONS, SessionApi, rejected, session_cookie};

/// Coalesced wakeups for committed Workbench changes and session revocations.
#[derive(Clone)]
pub(in crate::transport) struct Updates {
    /// A unit notification conveys no objects, positions, or credentials.
    changed: watch::Sender<()>,
    /// Bound the number of open connections across all local sessions.
    streams: Arc<Semaphore>,
}

impl Updates {
    /// Create an isolated feed for one listener and its Journal.
    pub(super) fn new() -> Self {
        Self {
            changed: watch::channel(()).0,
            streams: Arc::new(Semaphore::new(MAX_SESSIONS)),
        }
    }

    /// Wake subscribers after a committed public change or a session revocation.
    pub(in crate::transport) fn notify(&self) {
        self.changed.send_replace(());
    }
}

/// The authorization and flow-control state of one open stream.
struct Subscription {
    /// Rechecks the exact session on each notification.
    access: BrowserAccess,
    /// Opaque identity held by the server and the HTTP-only cookie.
    cookie: Uuid,
    /// This stream observes only future invalidations.
    changes: watch::Receiver<()>,
    /// A monotonic deadline closes an idle stream after session expiry.
    expires: tokio::time::Instant,
    /// Keep one capacity reservation until the stream ends.
    _stream: OwnedSemaphorePermit,
}

/// Open a bounded, session-scoped stream of resource invalidations.
pub(super) async fn subscribe(State(api): State<SessionApi>, headers: HeaderMap) -> Response {
    let changes = api.access.updates.changed.subscribe();
    let Some((cookie, session)) = session_cookie(&headers)
        .filter(|_| api.access.same_origin(&headers, false))
        .and_then(|cookie| {
            api.access
                .current(cookie, Instant::now())
                .map(|session| (cookie, session))
        })
    else {
        return rejected(StatusCode::UNAUTHORIZED, "unauthorized");
    };
    let Ok(permit) = api.access.updates.streams.clone().try_acquire_owned() else {
        return rejected(StatusCode::SERVICE_UNAVAILABLE, "updates_capacity");
    };
    let subscription = Subscription {
        access: api.access,
        cookie,
        changes,
        expires: session.expires.into(),
        _stream: permit,
    };
    let events = stream::unfold(Some(subscription), |subscription| async move {
        let mut state = subscription?;
        let changed = tokio::time::timeout_at(state.expires, state.changes.changed()).await;
        if !matches!(changed, Ok(Ok(())))
            || state.access.current(state.cookie, Instant::now()).is_none()
        {
            return Some((
                Ok::<_, Infallible>(Event::default().event("session-ended").data("{}")),
                None,
            ));
        }
        Some((
            Ok(Event::default().event("changed").data("{}")),
            Some(state),
        ))
    });
    Sse::new(events)
        .keep_alive(KeepAlive::default())
        .into_response()
}
