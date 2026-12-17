//! Start a configured Journal and bind the local server listener.

mod deployment;

use std::env;
use std::net::SocketAddr;
use std::path::Path;

use memscope_core::Journal;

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
    let listener = tokio::net::TcpListener::bind(address).await?;
    let local_address = listener.local_addr()?;
    let rules = journal.clone();
    let investigation = journal.clone();
    let (app, finding_watch) = transport::router(journal, local_address, web_dir, &operator_token)?;
    eprintln!("MemScope listening on http://{local_address}");
    tokio::select! {
        result = axum::serve(listener, app) => result?,
        () = finding_watch => {},
        () = rules.watch_continuous_checks() => {},
        () = investigation.watch_finding_use_signals() => {},
    }
    Ok(())
}
