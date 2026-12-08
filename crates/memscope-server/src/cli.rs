//! Command-line arguments and dispatch for the local Workbench.

use std::env;
use std::error::Error;
use std::fs::File;
use std::io::Read;
use std::net::SocketAddr;
use std::path::{Path, PathBuf};

use clap::{Parser, Subcommand};

use crate::{deployment, fixture, transport};

#[derive(Parser)]
#[command(name = "memscope", version, about, arg_required_else_help = true)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Start the local Journal and Workbench.
    Serve {
        /// Loopback address and port for the Journal and Workbench.
        #[arg(long, default_value = "127.0.0.1:5700")]
        listen: SocketAddr,
        /// Directory containing the built Workbench.
        #[arg(long, default_value = "web/dist", value_name = "DIR")]
        web_dir: PathBuf,
        /// Deployment file with the backend and execution grants.
        #[arg(long, default_value = "memscope-capture.json", value_name = "FILE")]
        capture_config: PathBuf,
        /// Journal-only registration for a previously qualified isolated writer.
        #[arg(long, value_name = "FILE")]
        native_write_registration: Option<PathBuf>,
    },
    /// Inspect recorded memory evidence.
    #[command(arg_required_else_help = true)]
    Memory {
        #[command(subcommand)]
        action: MemoryAction,
    },
    /// Work with verified native snapshots.
    #[command(arg_required_else_help = true)]
    Snapshot {
        #[command(subcommand)]
        action: SnapshotAction,
    },
    /// Prepare a registration for a qualified isolated writer.
    #[command(arg_required_else_help = true)]
    NativeWriteScope {
        #[command(subcommand)]
        action: NativeWriteScopeAction,
    },
}

#[derive(Subcommand)]
enum NativeWriteScopeAction {
    /// Generate a lifecycle and write a new Journal-only registration file.
    Prepare {
        /// Native scope of the qualified writer, such as a collection name.
        #[arg(value_name = "SCOPE")]
        native_scope: String,
        /// New registration file to load when starting its dedicated Journal.
        #[arg(
            long,
            default_value = "memscope-native-write.json",
            value_name = "FILE"
        )]
        output: PathBuf,
    },
}

#[derive(Subcommand)]
enum MemoryAction {
    /// Resolve a historical memory reference in a local fixture.
    Inspect {
        /// Trusted fixture containing the recorded memory evidence.
        #[arg(long, value_name = "FILE")]
        fixture: PathBuf,
        /// Historical memory reference encoded as JSON.
        #[arg(long, value_name = "JSON")]
        reference: String,
    },
}

#[derive(Subcommand)]
enum SnapshotAction {
    /// Import one verified snapshot record into the local Journal.
    #[command(after_help = "Set DATABASE_URL to the initialized local Journal database.")]
    Import {
        /// Approved snapshot manifest.
        #[arg(long, value_name = "FILE")]
        manifest: PathBuf,
        /// Directory containing the files named in the manifest.
        #[arg(long, value_name = "DIR")]
        artifact_dir: PathBuf,
    },
}

/// Parse the command line and dispatch to the selected local operation.
///
/// # Errors
///
/// Returns errors from local configuration or the requested operation. Clap
/// reports invalid arguments before dispatch and exits with a usage error.
pub(crate) fn run() -> Result<(), Box<dyn Error>> {
    match Cli::parse().command {
        Command::Serve {
            listen,
            web_dir,
            capture_config,
            native_write_registration,
        } => tokio::runtime::Runtime::new()?.block_on(transport::serve(
            listen,
            &web_dir,
            &capture_config,
            native_write_registration.as_deref(),
        )),
        Command::Memory {
            action: MemoryAction::Inspect { fixture, reference },
        } => fixture::inspect_memory(&fixture, &reference),
        Command::Snapshot {
            action:
                SnapshotAction::Import {
                    manifest,
                    artifact_dir,
                },
        } => import_snapshot(&manifest, &artifact_dir),
        Command::NativeWriteScope {
            action:
                NativeWriteScopeAction::Prepare {
                    native_scope,
                    output,
                },
        } => deployment::prepare_native_write_scope(native_scope, &output),
    }
}

fn import_snapshot(manifest: &Path, artifact_dir: &Path) -> Result<(), Box<dyn Error>> {
    const MAX_MANIFEST_BYTES: usize = 64 * 1024;
    let mut input = File::open(manifest)?.take(MAX_MANIFEST_BYTES as u64 + 1);
    let mut bytes = Vec::new();
    input.read_to_end(&mut bytes)?;
    if bytes.len() > MAX_MANIFEST_BYTES {
        return Err("snapshot manifest exceeds 64 KiB".into());
    }
    let receipt = tokio::runtime::Runtime::new()?.block_on(memscope_core::import_snapshot(
        &env::var("DATABASE_URL")?,
        serde_json::from_slice(&bytes)?,
        artifact_dir,
    ))?;
    println!("{}", serde_json::to_string(&receipt)?);
    Ok(())
}
