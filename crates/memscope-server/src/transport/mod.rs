//! Loopback HTTP and MCP transports for one local Journal.
//!
//! Both transports use the same Core for authorization and evidence queries.

mod http;
mod mcp;

pub use mcp::{InvestigationBridge, InvestigationMcp};

use std::net::SocketAddr;
use std::path::Path;

use axum::Router;
use axum::http::{HeaderMap, HeaderValue, header};
use memscope_core::Journal;
use tower_http::services::{ServeDir, ServeFile};
use tower_http::set_header::SetResponseHeaderLayer;

/// Assemble both Journal transports and the Workbench's local files.
///
/// # Errors
/// Rejects a supplied read credential that is not representable as
/// an HTTP header for the browser session.
pub(super) fn router(
    journal: Journal,
    local_address: SocketAddr,
    web_dir: &Path,
    read_token: &str,
) -> Result<(Router, impl Future<Output = ()>), header::InvalidHeaderValue> {
    let index = ServeFile::new(web_dir.join("index.html"));
    let (http, updates) = http::router(journal.clone(), local_address, read_token)?;
    let watched = journal.clone();
    let app = Router::new()
        .nest("/v1", http)
        .route_service("/workbench", index.clone())
        .route_service("/findings", index.clone())
        .route_service("/traces", index.clone())
        .route_service("/checks", index.clone())
        .route_service("/settings", index.clone())
        .route_service("/settings/connect", index)
        .merge(mcp::router(journal, local_address))
        .layer(SetResponseHeaderLayer::overriding(
            header::CACHE_CONTROL,
            HeaderValue::from_static("no-store"),
        ))
        .fallback_service(ServeDir::new(web_dir));
    Ok((app, async move {
        watched.watch_workbench_updates(|| updates.notify()).await
    }))
}

/// Extract a bearer credential or pass an empty credential to Core for rejection.
fn bearer(headers: &HeaderMap) -> &str {
    headers
        .get(header::AUTHORIZATION)
        .and_then(credential)
        .unwrap_or_default()
}

/// Decode only a Bearer header without accepting a second credential syntax.
fn credential(value: &HeaderValue) -> Option<&str> {
    value
        .to_str()
        .ok()
        .and_then(|value| value.strip_prefix("Bearer "))
}
