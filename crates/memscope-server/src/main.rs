//! Start the Workbench server. Operating the debugger requires no command shell.

use clap::Parser;
use std::net::SocketAddr;
use std::path::PathBuf;

/// Deployment-time listener settings. No request can grant additional permissions.
#[derive(Parser)]
struct Listener {
    /// Accept only local browser and SDK connections.
    #[arg(long, default_value = "127.0.0.1:5700")]
    listen: SocketAddr,
    /// Directory containing the compiled Workbench.
    #[arg(long, default_value = "web/dist")]
    web_dir: PathBuf,
    /// Registered sources and credentials, never served as web content.
    #[arg(long, default_value = "memscope-capture.json")]
    capture_config: PathBuf,
    /// A separately qualified single writer and storage lifetime.
    #[arg(long)]
    native_write_registration: Option<PathBuf>,
    /// Permit independent public-write review by an operator in this deployment.
    #[arg(long)]
    allow_write_review: bool,
    /// Permit browser decisions for verified changes on individually enrolled stopped targets.
    #[arg(long)]
    allow_repair_decisions: bool,
}

/// Boot one Journal with the grants selected by its owner.
#[tokio::main]
async fn main() -> std::process::ExitCode {
    let settings = Listener::parse();
    match memscope_server::serve(
        settings.listen,
        &settings.web_dir,
        &settings.capture_config,
        settings.native_write_registration.as_deref(),
        settings.allow_write_review,
        settings.allow_repair_decisions,
    )
    .await
    {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            std::process::ExitCode::FAILURE
        }
    }
}
