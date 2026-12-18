//! Command-line arguments and dispatch for the local Workbench.

mod check;
mod experiment;
mod input;
mod repair;
mod snapshot;
mod write_registration;

use std::error::Error;
use std::net::SocketAddr;
use std::path::PathBuf;

use clap::{Parser, Subcommand};

/// Top-level arguments for the `memscope` executable.
#[derive(Parser)]
#[command(name = "memscope", version, about, arg_required_else_help = true)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

/// Match the launcher's deployment to the exact enrolled source pair.
#[derive(clap::Args)]
struct Deployment {
    /// Deployment file with the backend and execution grants.
    #[arg(long, default_value = "memscope-capture.json", value_name = "FILE")]
    capture_config: PathBuf,
    /// Journal-only registration for a previously qualified isolated writer.
    #[arg(long, value_name = "FILE")]
    native_write_registration: Option<PathBuf>,
}

/// Operations exposed by the local executable.
#[derive(Subcommand)]
enum Command {
    /// Serve scoped evidence and unverified proposals for one prepared Finding.
    #[command(arg_required_else_help = true)]
    Analyst {
        #[command(subcommand)]
        action: AnalystAction,
    },
    /// Approve and evaluate checks on recorded evidence.
    #[command(arg_required_else_help = true)]
    Check {
        #[command(subcommand)]
        action: check::Action,
    },
    /// Start the local Journal and Workbench.
    Serve {
        /// Loopback address and port for the Journal and Workbench.
        #[arg(long, default_value = "127.0.0.1:5700")]
        listen: SocketAddr,
        /// Directory containing the built Workbench.
        #[arg(long, default_value = "web/dist", value_name = "DIR")]
        web_dir: PathBuf,
        #[command(flatten)]
        deployment: Deployment,
        /// Let the local operator independently review public memory integrity checks.
        #[arg(long)]
        allow_write_review: bool,
    },
    /// Admit a paired experiment or inspect its independently verified results.
    #[command(arg_required_else_help = true)]
    Experiment {
        #[command(subcommand)]
        action: experiment::Action,
    },
    /// Manage local authorization for a verified repair.
    #[command(arg_required_else_help = true)]
    Repair {
        #[command(subcommand)]
        action: repair::Action,
    },
    /// Account for one measured review, investigation or experiment attempt.
    RecordUsage {
        /// Owner-supplied cumulative or final receipt JSON. Use a dash for stdin.
        file: PathBuf,
    },
    /// Work with verified native snapshots.
    #[command(arg_required_else_help = true)]
    Snapshot {
        #[command(subcommand)]
        action: SnapshotAction,
    },
    /// Create a Journal registration for a verified isolated single writer.
    #[command(arg_required_else_help = true)]
    NativeWriteScope {
        #[command(subcommand)]
        action: NativeWriteScopeAction,
    },
}

#[derive(Subcommand)]
enum AnalystAction {
    /// Serve the selected Finding's evidence over MCP stdio.
    Evidence {
        /// Prepared Finding identity.
        #[arg(long)]
        finding: String,
        /// Exact Finding revision.
        #[arg(long)]
        revision: String,
        #[command(flatten)]
        deployment: Deployment,
    },
}

#[derive(Subcommand)]
enum NativeWriteScopeAction {
    /// Write a new registration file for the verified single-writer scope.
    Prepare {
        /// Backend scope served by the verified writer, such as a collection.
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
pub(super) fn run() -> Result<(), Box<dyn Error>> {
    match Cli::parse().command {
        Command::Analyst {
            action:
                AnalystAction::Evidence {
                    finding,
                    revision,
                    deployment,
                },
        } => tokio::runtime::Runtime::new()?.block_on(async move {
            let reference = memscope_protocol::finding::FindingRef {
                id: finding,
                revision,
            };
            let mcp = memscope_server::InvestigationMcp::open(
                reference,
                &deployment.capture_config,
                deployment.native_write_registration.as_deref(),
            )
            .await
            .map_err(|error| -> Box<dyn Error> { error })?;
            mcp.serve(tokio::io::stdin(), tokio::io::stdout()).await?;
            Ok(())
        }),
        Command::RecordUsage { file } => {
            let id = tokio::runtime::Runtime::new()?.block_on(
                memscope_core::operations::record_usage(
                    &std::env::var("DATABASE_URL")?,
                    input::read_json(&file)?,
                ),
            )?;
            println!("{}", serde_json::to_string(&id)?);
            Ok(())
        }
        Command::Check { action } => action.run(),
        Command::Experiment { action } => action.run(),
        Command::Repair { action } => action.run(),
        Command::Serve {
            listen,
            web_dir,
            deployment,
            allow_write_review,
        } => tokio::runtime::Runtime::new()?.block_on(memscope_server::serve(
            listen,
            &web_dir,
            &deployment.capture_config,
            deployment.native_write_registration.as_deref(),
            allow_write_review,
        )),
        Command::Snapshot {
            action:
                SnapshotAction::Import {
                    manifest,
                    artifact_dir,
                },
        } => snapshot::import(&manifest, &artifact_dir),
        Command::NativeWriteScope {
            action:
                NativeWriteScopeAction::Prepare {
                    native_scope,
                    output,
                },
        } => write_registration::prepare(native_scope, &output),
    }
}
