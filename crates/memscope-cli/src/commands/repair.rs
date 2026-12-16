//! Local owner commands. Browser and Analyst credentials cannot authorize repair.

use std::{env, error::Error, path::PathBuf};

use clap::Subcommand;
use memscope_core::repairs::{approve_demo, register_demo};
use uuid::Uuid;

use super::input::read_json;

/// Register the restored demo and approve one exact published native replacement.
#[derive(Subcommand)]
pub(super) enum Action {
    /// Register a dedicated, stopped demo from a qualified native baseline.
    RegisterDemo {
        /// Reviewed registration JSON, or a dash for stdin.
        file: PathBuf,
    },
    /// Authorize a published change for that demo. Does not execute it.
    Approve {
        /// Exact experiment identity from its published comparison.
        experiment: Uuid,
        /// Exact comparison revision printed at publication.
        revision: i64,
        /// Registered demo deployment.
        demo: Uuid,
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
            let value = match self {
                Self::RegisterDemo { file } => {
                    serde_json::to_value(register_demo(&origin, read_json(&file)?).await?)?
                }
                Self::Approve {
                    experiment,
                    revision,
                    demo,
                    expires_at,
                } => serde_json::to_value(
                    approve_demo(&origin, experiment, revision, demo, expires_at).await?,
                )?,
            };
            println!("{}", serde_json::to_string(&value)?);
            Ok(())
        })
    }
}
