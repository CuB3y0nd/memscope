//! Loopback transports for the local Journal workbench.

mod http;
mod mcp;

use std::env;
use std::net::SocketAddr;

use axum::Router;
use axum::http::{HeaderMap, HeaderValue, header};
use memscope_core::{CaptureSource, CaptureSources, Journal};
use tower_http::services::ServeDir;
use tower_http::set_header::SetResponseHeaderLayer;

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

fn bearer(headers: &HeaderMap) -> &str {
    headers
        .get(header::AUTHORIZATION)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.strip_prefix("Bearer "))
        .unwrap_or_default()
}
