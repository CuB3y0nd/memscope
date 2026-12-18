//! Local owner commands. Browser and Analyst credentials cannot authorize repair.

use std::{env, error::Error, path::PathBuf};

use clap::Subcommand;
use memscope_core::repairs;
use uuid::Uuid;

use super::input::read_json;

/// Register the restored target and approve one exact published native replacement.
#[derive(Subcommand)]
pub(super) enum Action {
    /// Consume one approval against a new, empty target Journal before native dispatch.
    Claim {
        /// Published experiment identity.
        experiment: Uuid,
        /// Exact comparison revision approved by the owner.
        revision: i64,
        /// Stopped repair target identity.
        target: Uuid,
    },
    /// Record an executor receipt, including a failed or uncertain outcome.
    Record {
        /// Receipt JSON, or a dash for stdin.
        file: PathBuf,
    },
    /// Reserve the frozen tasks and independent inputs after a confirmed commit.
    PrepareRecheck {
        /// Recheck reservation JSON, or a dash for stdin.
        file: PathBuf,
    },
    /// Bind the fresh state, original behavior and normal regression evidence.
    Recheck {
        /// Fresh check references and final capture claims, or a dash for stdin.
        file: PathBuf,
    },
    /// Register a stopped test instance restored from a verified native baseline.
    RegisterTarget {
        /// Reviewed registration JSON, or a dash for stdin.
        file: PathBuf,
    },
    /// Authorize a published change for that target. Does not execute it.
    Approve {
        /// Exact experiment identity from its published comparison.
        experiment: Uuid,
        /// Exact comparison revision printed at publication.
        revision: i64,
        /// Registered repair target.
        target: Uuid,
        /// Explicit approval cutoff as Unix seconds.
        #[arg(long)]
        expires_at: i64,
    },
}

impl Action {
    /// Require the origin Journal's local owner connection and print the result.
    ///
    /// # Errors
    /// Reports missing configuration, invalid inputs, and rejected authorization.
    pub(super) fn run(self) -> Result<(), Box<dyn Error>> {
        let origin = env::var("DATABASE_URL")?;
        tokio::runtime::Runtime::new()?.block_on(async {
            let recheck_url = || env::var("MEMSCOPE_RECHECK_DATABASE_URL");
            let value = match self {
                Self::Claim {
                    experiment,
                    revision,
                    target,
                } => serde_json::to_value(
                    repairs::claim(&origin, &recheck_url()?, experiment, revision, target).await?,
                )?,
                Self::Record { file } => serde_json::to_value(
                    repairs::record(&origin, recheck_url().ok().as_deref(), read_json(&file)?)
                        .await?,
                )?,
                Self::PrepareRecheck { file } => serde_json::to_value(
                    repairs::prepare_recheck(&origin, &recheck_url()?, read_json(&file)?).await?,
                )?,
                Self::Recheck { file } => serde_json::to_value(
                    repairs::recheck(&origin, &recheck_url()?, read_json(&file)?).await?,
                )?,
                Self::RegisterTarget { file } => serde_json::to_value(
                    repairs::register_target(&origin, read_json(&file)?).await?,
                )?,
                Self::Approve {
                    experiment,
                    revision,
                    target,
                    expires_at,
                } => serde_json::to_value(
                    repairs::approve(&origin, experiment, revision, target, expires_at).await?,
                )?,
            };
            println!("{}", serde_json::to_string(&value)?);
            Ok(())
        })
    }
}
