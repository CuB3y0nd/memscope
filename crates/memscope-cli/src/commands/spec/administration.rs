//! Local rule administration and evaluation through the shared Core workflow.

use std::env;
use std::error::Error;
use std::path::PathBuf;

use clap::{Subcommand, ValueEnum};
use memscope_core::{RuleAdministration, RuleApproval};
use memscope_protocol::CheckMode;

use super::{has_source_extension, read_source};

/// Privileged operations on the initialized Journal using the owner's DSN.
#[derive(Subcommand)]
pub(in crate::commands) enum RuleAction {
    /// Approve one compiled declaration for the registered source.
    Approve {
        /// Standalone .mspec file.
        file: PathBuf,
        /// Name of the declaration to approve.
        #[arg(long)]
        rule: String,
        /// Actual registered source.
        #[arg(long)]
        source: String,
        /// Independently approved rule purpose and scope.
        #[arg(long)]
        basis: String,
        /// Restrict all results and references to the owner.
        #[arg(long)]
        private: bool,
        /// The obligation may use an authenticated independent statement.
        #[arg(long)]
        allow_attestation: bool,
        /// The independent protocol permits explicit absence of obligations.
        #[arg(long)]
        allow_empty_reference: bool,
        /// The approved scope genuinely requires the referenced facts.
        #[arg(long)]
        fact_supply: bool,
        /// Select checks explicitly or admit matching new observations automatically.
        #[arg(long, value_enum, default_value = "selected")]
        mode: Mode,
    },
}

/// Command-line choice for the immutable approval mode.
#[derive(Clone, ValueEnum)]
pub(in crate::commands) enum Mode {
    /// Run a check only after explicit selection or a frozen plan.
    Selected,
    /// Evaluate eligible matching events committed after approval.
    Continuous,
}

impl From<Mode> for CheckMode {
    fn from(mode: Mode) -> Self {
        match mode {
            Mode::Selected => Self::Selected,
            Mode::Continuous => Self::Continuous,
        }
    }
}

impl RuleAction {
    /// Run the authorized command and print its JSON result.
    ///
    /// # Errors
    /// Reports invalid input, owner configuration or a failed check operation.
    pub(in crate::commands) fn run(self) -> Result<(), Box<dyn Error>> {
        let url = env::var("DATABASE_URL")?;
        tokio::runtime::Runtime::new()?.block_on(async {
            let admin = RuleAdministration::connect(&url).await?;
            let value = match self {
                Self::Approve {
                    file,
                    rule,
                    source,
                    basis,
                    private,
                    allow_attestation,
                    allow_empty_reference,
                    fact_supply,
                    mode,
                } => {
                    if !has_source_extension(&file) || !std::fs::symlink_metadata(&file)?.is_file()
                    {
                        return Err("expected one regular .mspec file".into());
                    }
                    serde_json::to_value(
                        admin
                            .approve(
                                &read_source(&file)?,
                                &rule,
                                &source,
                                &basis,
                                RuleApproval {
                                    mode: mode.into(),
                                    private,
                                    attestation_allowed: allow_attestation,
                                    empty_reference_allowed: allow_empty_reference,
                                    fact_supply_verified: fact_supply,
                                },
                            )
                            .await?,
                    )?
                }
            };
            println!("{}", serde_json::to_string(&value)?);
            Ok(())
        })
    }
}
