//! Local rule operations through the Journal owner connection.

use std::env;
use std::error::Error;
use std::path::PathBuf;

use clap::Subcommand;
use memscope_core::RuleAdministration;
use memscope_protocol::{EventRef, JournalPosition};

use super::{has_source_extension, read_source};

/// Privileged operations. Each command uses the initialized local Journal.
#[derive(Subcommand)]
pub(in crate::commands) enum RuleAction {
    /// Approve a local Selected rule without running it.
    Approve {
        /// Standalone MemSpec source file.
        file: PathBuf,
        /// Name of the declaration to approve.
        #[arg(long)]
        rule: String,
        /// Registered Execution Hook identity.
        #[arg(long)]
        source: String,
        /// Independent justification for the approved obligation.
        #[arg(long)]
        basis: String,
    },
    /// Evaluate an approved rule on an exact recorded task result.
    Evaluate {
        /// Previously approved binding identity.
        #[arg(long)]
        rule_id: String,
        /// Registered Execution Hook identity.
        #[arg(long)]
        source: String,
        /// Source-local event ID of the recorded task result.
        #[arg(long)]
        event: String,
        /// Inclusive Journal position, as a canonical decimal string.
        #[arg(long)]
        through: String,
    },
    /// Stop new selections for an approval while keeping existing results.
    Revoke {
        /// Previously approved binding identity.
        #[arg(long)]
        rule_id: String,
    },
}

impl RuleAction {
    /// Run the local administrative command using DATABASE_URL and print JSON.
    ///
    /// # Errors
    /// Reports missing configuration, validation and storage failures.
    pub(in crate::commands) fn run(self) -> Result<(), Box<dyn Error>> {
        let database_url = env::var("DATABASE_URL")?;
        tokio::runtime::Runtime::new()?.block_on(async {
            let admin = RuleAdministration::connect(&database_url).await?;
            match self {
                Self::Approve {
                    file,
                    rule,
                    source,
                    basis,
                } => {
                    if !has_source_extension(&file) || !std::fs::symlink_metadata(&file)?.is_file()
                    {
                        return Err("expected one regular .mspec file".into());
                    }
                    let original = read_source(&file)?;
                    let rule_id = admin.approve(&original, &rule, &source, &basis).await?;
                    println!("{}", serde_json::to_string(&rule_id)?);
                }
                Self::Evaluate {
                    rule_id,
                    source,
                    event,
                    through,
                } => {
                    let through = JournalPosition::try_from(through)?;
                    let subject = EventRef {
                        source_id: source,
                        event_id: event,
                    };
                    let result = admin.evaluate(&rule_id, subject, through).await?;
                    println!("{}", serde_json::to_string(&result)?);
                }
                Self::Revoke { rule_id } => {
                    admin.revoke(&rule_id).await?;
                    println!("null");
                }
            }
            Ok(())
        })
    }
}
