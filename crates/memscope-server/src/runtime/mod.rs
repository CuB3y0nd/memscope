//! Start a configured Journal and bind the local server listener.

mod deployment;

use std::env;
use std::net::SocketAddr;
use std::path::Path;

use memscope_core::Journal;

use crate::transport;

/// Open the Journal with its configured source grants and serve the local Workspace.
///
/// The runtime reads `DATABASE_URL` and `MEMSCOPE_READ_TOKEN` from the deployment
/// environment. The caller supplies the loopback listen address, built Web files,
/// capture configuration, and optional isolated writer and check credentials.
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
    check_access: Option<&Path>,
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
    let journal = if let Some(path) = check_access {
        let access = serde_json::from_slice(&std::fs::read(path)?)
            .map_err(|_| "invalid check access configuration")?;
        journal.with_check_access(access)?
    } else {
        journal
    };
    let listener = tokio::net::TcpListener::bind(address).await?;
    let local_address = listener.local_addr()?;
    let rules = journal.clone();
    let (app, finding_watch) = transport::router(journal, local_address, web_dir, &read_token)?;
    eprintln!("MemScope listening on http://{local_address}");
    tokio::select! {
        result = axum::serve(listener, app) => result?,
        () = finding_watch => {},
        () = rules.watch_continuous_checks() => {},
    }
    Ok(())
}
