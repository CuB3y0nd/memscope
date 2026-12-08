//! Loopback HTTP and MCP transports for one local Journal.
//!
//! Both transports use the same Core for authorization and evidence queries.

mod http;
mod mcp;

use std::env;
use std::net::SocketAddr;

use axum::Router;
use axum::http::{HeaderMap, HeaderValue, header};
use memscope_core::{CaptureSource, CaptureSources, Journal, NativeWriteScope};
use tower_http::services::ServeDir;
use tower_http::set_header::SetResponseHeaderLayer;

/// Open the Journal with its configured source grants and serve the local Workbench.
///
/// # Errors
///
/// Returns an error for invalid configuration, a non-loopback listen address,
/// or a failure to open the Journal or serve the listener.
pub(crate) async fn serve() -> Result<(), Box<dyn std::error::Error>> {
    let address: SocketAddr = env::var("MEMSCOPE_LISTEN")
        .unwrap_or_else(|_| "127.0.0.1:5700".to_owned())
        .parse()?;
    if !address.ip().is_loopback() {
        return Err("the local workbench requires a loopback listen address".into());
    }
    let sources = CaptureSources {
        backend: CaptureSource {
            id: env::var("MEMSCOPE_SOURCE_ID")?,
            ingest_token: env::var("MEMSCOPE_INGEST_TOKEN")?,
        },
        execution: CaptureSource {
            id: env::var("MEMSCOPE_EXECUTION_SOURCE_ID")?,
            ingest_token: env::var("MEMSCOPE_EXECUTION_TOKEN")?,
        },
        native_write_scope: native_write_scope()?,
    };
    let journal = Journal::open(
        &env::var("DATABASE_URL")?,
        sources,
        env::var("MEMSCOPE_READ_TOKEN")?,
    )
    .await?;
    let listener = tokio::net::TcpListener::bind(address).await?;
    let local_address = listener.local_addr()?;
    let app = Router::new()
        .nest("/v1", http::router(journal.clone()))
        .merge(mcp::router(journal, local_address))
        .layer(SetResponseHeaderLayer::overriding(
            header::CACHE_CONTROL,
            HeaderValue::from_static("no-store"),
        ))
        .fallback_service(ServeDir::new(
            env::var("MEMSCOPE_WEB_DIR").unwrap_or_else(|_| "web/dist".to_owned()),
        ));
    eprintln!("MemScope listening on http://{local_address}");
    axum::serve(listener, app).await?;
    Ok(())
}

/// Read the administrator's optional scope registration as one configuration pair.
fn native_write_scope() -> Result<Option<NativeWriteScope>, Box<dyn std::error::Error>> {
    match (
        env::var("MEMSCOPE_NATIVE_WRITE_SCOPE"),
        env::var("MEMSCOPE_NATIVE_WRITE_LIFECYCLE"),
    ) {
        (Ok(native_scope), Ok(scope_lifecycle)) => Ok(Some(NativeWriteScope { native_scope, scope_lifecycle })),
        (Err(env::VarError::NotPresent), Err(env::VarError::NotPresent)) => Ok(None),
        _ => Err("set both MEMSCOPE_NATIVE_WRITE_SCOPE and MEMSCOPE_NATIVE_WRITE_LIFECYCLE for an isolated write scope".into()),
    }
}

/// Extract a bearer credential or pass an empty credential to Core for rejection.
fn bearer(headers: &HeaderMap) -> &str {
    headers
        .get(header::AUTHORIZATION)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.strip_prefix("Bearer "))
        .unwrap_or_default()
}
