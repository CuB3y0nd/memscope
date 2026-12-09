//! Command-line arguments and dispatch for the local Workbench.

use std::env;
use std::error::Error;
use std::fs::File;
use std::io::Read;
use std::net::SocketAddr;
use std::path::{Path, PathBuf};

use clap::{Parser, Subcommand};
use serde::de::DeserializeOwned;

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
    /// Run an independent check against recorded evidence.
    #[command(arg_required_else_help = true)]
    Check {
        /// Registered check to run.
        #[command(subcommand)]
        action: CheckAction,
    },
    /// Prepare a registration for a qualified isolated writer.
    #[command(arg_required_else_help = true)]
    NativeWriteScope {
        #[command(subcommand)]
        action: NativeWriteScopeAction,
    },
}

/// Local administrative check operations.
#[derive(Subcommand)]
enum CheckAction {
    /// Check an observed task claim against one independently approved fact.
    #[command(after_help = "Set DATABASE_URL to the initialized local Journal database.")]
    CurrentFact {
        /// Independently approved specification JSON.
        #[arg(long, value_name = "FILE")]
        specification: PathBuf,
        /// ID of the task in the specification's Execution Hook.
        #[arg(long, value_name = "UUID")]
        run_id: String,
        /// Actual business time with an explicit UTC offset.
        #[arg(long, value_name = "TIMESTAMP")]
        as_of: Option<String>,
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
        Command::Check {
            action:
                CheckAction::CurrentFact {
                    specification,
                    run_id,
                    as_of,
                },
        } => check_current_fact(&specification, &run_id, as_of.as_deref()),
        Command::NativeWriteScope {
            action:
                NativeWriteScopeAction::Prepare {
                    native_scope,
                    output,
                },
        } => deployment::prepare_native_write_scope(native_scope, &output),
    }
}

/// Save an independent result for one previously recorded local task.
fn check_current_fact(
    specification: &Path,
    run_id: &str,
    as_of: Option<&str>,
) -> Result<(), Box<dyn Error>> {
    let approved = read_admin_input(specification, "current fact specification")?;
    let result = tokio::runtime::Runtime::new()?.block_on(memscope_core::check_current_fact(
        &env::var("DATABASE_URL")?,
        approved,
        run_id,
        as_of,
    ))?;
    println!("{}", serde_json::to_string(&result)?);
    Ok(())
}

/// Import an approved snapshot through the local administrative connection.
fn import_snapshot(manifest: &Path, artifact_dir: &Path) -> Result<(), Box<dyn Error>> {
    let approved = read_admin_input(manifest, "snapshot manifest")?;
    let receipt = tokio::runtime::Runtime::new()?.block_on(memscope_core::import_snapshot(
        &env::var("DATABASE_URL")?,
        approved,
        artifact_dir,
    ))?;
    println!("{}", serde_json::to_string(&receipt)?);
    Ok(())
}

/// Read bounded, local administrator input without exposing its contents in errors.
fn read_admin_input<T: DeserializeOwned>(path: &Path, label: &str) -> Result<T, Box<dyn Error>> {
    const MAX_INPUT_BYTES: usize = 64 * 1024;
    let mut input = File::open(path)?.take(MAX_INPUT_BYTES as u64 + 1);
    let mut bytes = Vec::new();
    input.read_to_end(&mut bytes)?;
    if bytes.len() > MAX_INPUT_BYTES {
        return Err(format!("{label} exceeds 64 KiB").into());
    }
    Ok(serde_json::from_slice(&bytes)?)
}
