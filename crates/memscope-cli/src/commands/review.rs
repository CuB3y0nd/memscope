//! Owner-only release and withdrawal of independently reviewed evidence.

use std::{env, error::Error, path::PathBuf};

use clap::Subcommand;
use memscope_core::reviews::ReviewPublication;
use uuid::Uuid;

use super::input::read_json;

/// Local publication operations. No browser session can invoke them.
#[derive(Subcommand)]
pub(super) enum Action {
    /// Approve every excerpt in a verified local export for Workbench readers.
    Publish {
        /// Inspected release JSON, or a dash for stdin.
        file: PathBuf,
    },
    /// Remove the approved excerpts and retire the current publication link.
    Withdraw {
        /// Publication identity printed by the owner at release.
        id: Uuid,
    },
}

impl Action {
    /// Use only the owner's connection to the destination Journal.
    ///
    /// # Errors
    /// Returns errors for invalid inputs, unavailable storage or conflicting releases.
    pub(super) fn run(self) -> Result<(), Box<dyn Error>> {
        let url = env::var("DATABASE_URL")?;
        tokio::runtime::Runtime::new()?.block_on(async {
            match self {
                Self::Publish { file } => {
                    let release: ReviewPublication = read_json(&file)?;
                    println!("{}", release.publish(&url).await?);
                }
                Self::Withdraw { id } => ReviewPublication::withdraw(&url, id).await?,
            }
            Ok(())
        })
    }
}
