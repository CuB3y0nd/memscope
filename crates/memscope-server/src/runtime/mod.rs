//! Start a configured Journal and bind the local server listener.

mod deployment;

use std::env;
use std::net::SocketAddr;
use std::path::Path;

use memscope_core::Journal;
use memscope_protocol::finding::FindingRef;

use crate::transport;

/// Open the Journal with its configured source grants and serve the local Workbench.
///
/// The runtime reads `DATABASE_URL` and `MEMSCOPE_READ_TOKEN` from the deployment
/// environment. The latter is the local operator credential. The caller supplies
/// the loopback listen address, built Web files, capture configuration, and
/// optional isolated writer registration.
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
    allow_write_review: bool,
) -> Result<(), Box<dyn std::error::Error>> {
    if !address.ip().is_loopback() {
        return Err("the local workbench requires a loopback listen address".into());
    }
    let operator_token = env::var("MEMSCOPE_READ_TOKEN")?;
    let journal = Journal::open(
        &env::var("DATABASE_URL")?,
        deployment::capture_sources(capture_config, native_write_registration)?,
        operator_token.clone(),
    )
    .await?;
    let journal = if allow_write_review {
        journal.with_public_write_review()
    } else {
        journal
    };
    let listener = tokio::net::TcpListener::bind(address).await?;
    let local_address = listener.local_addr()?;
    let checks = journal.clone();
    let investigation = journal.clone();
    let (app, finding_watch) = transport::router(journal, local_address, web_dir, &operator_token)?;
    eprintln!("MemScope listening on http://{local_address}");
    tokio::select! {
        result = axum::serve(listener, app) => result?,
        () = finding_watch => {},
        () = checks.watch_continuous_checks() => {},
        () = investigation.watch_finding_use_signals() => {},
    }
    Ok(())
}

/// Serve MCP stdio for a single investigator-prepared Finding.
/// The operator credential remains in this trusted local process; the MCP peer
/// receives only the admitted evidence and cannot request a different subject.
///
/// # Errors
/// Returns a configuration, authorization, or scoped MCP failure.
pub async fn serve_analyst_evidence(
    finding: FindingRef,
    capture_config: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let operator_token = env::var("MEMSCOPE_READ_TOKEN")?;
    let journal = Journal::open(
        &env::var("DATABASE_URL")?,
        deployment::capture_sources(capture_config, None)?,
        operator_token.clone(),
    )
    .await?;
    let investigation = journal.open_investigation(&operator_token, finding).await?;
    transport::serve_investigation(investigation, tokio::io::stdin(), tokio::io::stdout()).await
}
