//! Local rule administration and evaluation through the shared Core workflow.

use std::env;
use std::error::Error;
use std::path::PathBuf;

use clap::{Subcommand, ValueEnum};
use memscope_core::{RuleAdministration, RuleApproval};
use memscope_protocol::{CheckMode, ReferenceSource, RuleRef};
use serde::Deserialize;

use crate::commands::input::read_json;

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
    /// Inspect the current authorized inputs for a Selected check.
    Prepare {
        /// Request with actual rule and event references.
        file: PathBuf,
    },
    /// Register an authorized check and any explicit reference approval.
    Run {
        /// The same JSON request as the Workbench submission.
        file: PathBuf,
    },
    /// Freeze independent material and optionally bind it to an observed subject.
    ImportReference {
        /// The same independent input request as the specifications resource.
        file: PathBuf,
    },
    /// Approve independent material before a private rule's subjects exist.
    FreezeReference {
        /// Private rule, independent text and its source as JSON.
        file: PathBuf,
    },
    /// Approve reviewed independent excerpt text for a public comparison.
    FreezeComparisonReference {
        /// Public rule, independent text and its approved excerpt as JSON.
        file: PathBuf,
    },
    /// Refresh a pending job before independently reviewing its predicates.
    Pending {
        /// Durable job ID.
        #[arg(long)]
        job_id: String,
    },
    /// Store independently verified decisions for the exact frozen batch.
    Verify {
        /// Reviewer's verified judgments.
        file: PathBuf,
        /// Durable job ID.
        #[arg(long)]
        job_id: String,
    },
    /// Read a retained result with the owner's Journal connection.
    ReadCheck {
        /// Immutable result identity.
        #[arg(long)]
        check_id: String,
    },
    /// Stop new work under one exact approved revision.
    Revoke {
        /// Binding identity.
        #[arg(long)]
        rule_id: String,
        /// Exact revision shown at approval.
        #[arg(long)]
        revision: String,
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

/// Inputs kept on the owner side until the regular check selects a real subject.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct FrozenReference {
    rule: RuleRef,
    texts: Vec<String>,
    source: ReferenceSource,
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
                Self::Prepare { file } => {
                    serde_json::to_value(admin.prepare(read_json(&file)?).await?)?
                }
                Self::Run { file } => serde_json::to_value(admin.run(read_json(&file)?).await?)?,
                Self::ImportReference { file } => {
                    serde_json::to_value(admin.import_reference(read_json(&file)?).await?)?
                }
                Self::FreezeReference { file } => {
                    let input: FrozenReference = read_json(&file)?;
                    serde_json::to_value(
                        admin
                            .freeze_reference(&input.rule, input.texts, input.source)
                            .await?,
                    )?
                }
                Self::FreezeComparisonReference { file } => {
                    let input: FrozenReference = read_json(&file)?;
                    serde_json::to_value(
                        admin
                            .freeze_comparison_reference(&input.rule, input.texts, input.source)
                            .await?,
                    )?
                }
                Self::Pending { job_id } => serde_json::to_value(admin.pending(&job_id).await?)?,
                Self::Verify { file, job_id } => {
                    serde_json::to_value(admin.verify(&job_id, read_json(&file)?).await?)?
                }
                Self::ReadCheck { check_id } => serde_json::to_value(admin.read(&check_id).await?)?,
                Self::Revoke { rule_id, revision } => {
                    admin
                        .revoke(&RuleRef {
                            id: rule_id,
                            revision,
                        })
                        .await?;
                    serde_json::Value::Null
                }
            };
            println!("{}", serde_json::to_string(&value)?);
            Ok(())
        })
    }
}
