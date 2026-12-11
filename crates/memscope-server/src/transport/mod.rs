//! Loopback HTTP and MCP transports for one local Journal.
//!
//! Both transports use the same Core for authorization and evidence queries.

mod http;
mod mcp;
mod session;

use std::env;
use std::net::SocketAddr;
use std::path::Path;

use axum::Router;
use axum::http::{HeaderMap, HeaderValue, header};
use memscope_core::Journal;
use tower_http::services::{ServeDir, ServeFile};
use tower_http::set_header::SetResponseHeaderLayer;

use crate::deployment;

/// Open the Journal with its configured source grants and serve the local Workspace.
///
/// The runtime reads `DATABASE_URL` and `MEMSCOPE_READ_TOKEN` from the deployment
/// environment. The caller supplies the loopback listen address, built Web files,
/// capture configuration, and optional isolated writer registration.
///
/// # Errors
///
/// Returns an error for invalid configuration, a non-loopback listen address,
/// or a failure to open the Journal or serve the listener.
pub async fn serve(
    address: SocketAddr,
    web_dir: &Path,
    capture_config: &Path,
    native_write_registration: Option<&Path>,
) -> Result<(), Box<dyn std::error::Error>> {
    if !address.ip().is_loopback() {
        return Err("the local workbench requires a loopback listen address".into());
    }
    let read_token = env::var("MEMSCOPE_READ_TOKEN")?;
    let journal = Journal::open(
        &env::var("DATABASE_URL")?,
        deployment::capture_sources(capture_config, native_write_registration)?,
        read_token.clone(),
    )
    .await?;
    let listener = tokio::net::TcpListener::bind(address).await?;
    let local_address = listener.local_addr()?;
    let access = session::BrowserAccess::new(local_address, &read_token)?;
    let index = ServeFile::new(web_dir.join("index.html"));
    let app = Router::new()
        .nest("/v1", http::router(journal.clone(), access))
        .route_service("/workspace", index.clone())
        .route_service("/workspace/{*selection}", index.clone())
        .route_service("/setup", index)
        .merge(mcp::router(journal, local_address))
        .layer(SetResponseHeaderLayer::overriding(
            header::CACHE_CONTROL,
            HeaderValue::from_static("no-store"),
        ))
        .fallback_service(ServeDir::new(web_dir));
    eprintln!("MemScope listening on http://{local_address}");
    axum::serve(listener, app).await?;
    Ok(())
}

/// Extract a bearer credential or pass an empty credential to Core for rejection.
fn bearer(headers: &HeaderMap) -> &str {
    headers
        .get(header::AUTHORIZATION)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.strip_prefix("Bearer "))
        .unwrap_or_default()
}
