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
    allow_repair_decisions: bool,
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
    let journal = if allow_repair_decisions {
        journal.with_repair_decisions()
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

impl transport::InvestigationMcp {
    /// Bind one prepared public Finding to this launch. The trusted process
    /// retains the operator credential, separate from every MCP peer.
    ///
    /// # Errors
    /// Rejects invalid configuration, unsupported grants and stale Findings.
    pub async fn open(
        finding: FindingRef,
        round: i16,
        capture_config: &Path,
        native_write_registration: Option<&Path>,
    ) -> Result<Self, Box<dyn std::error::Error + Send + Sync>> {
        let operator_token = env::var("MEMSCOPE_READ_TOKEN")?;
        let journal = Journal::attach(
            &env::var("DATABASE_URL")?,
            deployment::capture_sources(capture_config, native_write_registration)?,
            operator_token.clone(),
        )
        .await?;
        let scope = journal
            .open_investigation(&operator_token, finding, round)
            .await?;
        Ok(Self::new(scope))
    }
}
