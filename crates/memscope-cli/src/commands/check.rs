//! Approve registered checks and review immutable results as the Journal owner.

use std::env;
use std::error::Error;
use std::path::PathBuf;

use clap::Subcommand;
use memscope_core::checks::CheckAdministration;
use memscope_protocol::check::{CheckRef, ReferenceSource};
use serde::Deserialize;

use super::input::read_json;

/// Owner commands for registered checks and independently approved inputs.
#[derive(Subcommand)]
pub(super) enum Action {
    /// Approve check settings supplied as the same JSON used by Workbench.
    Approve {
        /// Settings file or a dash to read from stdin.
        file: PathBuf,
    },
    /// Inspect the current authorized inputs for a Selected check.
    Prepare {
        /// Request with actual check and event references.
        file: PathBuf,
    },
    /// Register an authorized check and any explicit reference approval.
    Run {
        /// The same JSON request as the Workbench submission.
        file: PathBuf,
    },
    /// Freeze independent material and optionally bind it to an observed subject.
    ImportReference {
        /// The same independent input request as the Workbench.
        file: PathBuf,
    },
    /// Approve independent material before a private check's subjects exist.
    FreezeReference {
        /// Private check, independent text and its source as JSON.
        file: PathBuf,
    },
    /// Approve reviewed independent excerpt text for a public comparison.
    FreezeComparisonReference {
        /// Public check, independent text and its approved excerpt as JSON.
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
        approval_id: String,
        /// Exact revision shown at approval.
        #[arg(long)]
        revision: String,
    },
}

/// Inputs kept on the owner side until the regular check selects a real subject.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct FrozenReference {
    check: CheckRef,
    texts: Vec<String>,
    source: ReferenceSource,
}

impl Action {
    /// Run an owner command against the configured Journal and print its JSON receipt.
    ///
    /// # Errors
    /// Returns invalid input, owner connection, and check operation errors.
    pub(super) fn run(self) -> Result<(), Box<dyn Error>> {
        let url = env::var("DATABASE_URL")?;
        tokio::runtime::Runtime::new()?.block_on(async {
            let admin = CheckAdministration::connect(&url).await?;
            let value = match self {
                Self::Approve { file } => {
                    serde_json::to_value(admin.approve_registered_check(read_json(&file)?).await?)?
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
                            .freeze_reference(&input.check, input.texts, input.source)
                            .await?,
                    )?
                }
                Self::FreezeComparisonReference { file } => {
                    let input: FrozenReference = read_json(&file)?;
                    serde_json::to_value(
                        admin
                            .freeze_comparison_reference(&input.check, input.texts, input.source)
                            .await?,
                    )?
                }
                Self::Pending { job_id } => serde_json::to_value(admin.pending(&job_id).await?)?,
                Self::Verify { file, job_id } => {
                    serde_json::to_value(admin.verify(&job_id, read_json(&file)?).await?)?
                }
                Self::ReadCheck { check_id } => serde_json::to_value(admin.read(&check_id).await?)?,
                Self::Revoke {
                    approval_id,
                    revision,
                } => {
                    admin
                        .revoke(&CheckRef {
                            id: approval_id,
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
