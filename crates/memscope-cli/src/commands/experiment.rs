//! Local owner commands for a paired experiment admission and evidence binding.

use std::{env, error::Error, path::PathBuf};

use clap::Subcommand;
use memscope_core::experiments::ExperimentAdministration;
use uuid::Uuid;

use super::input::read_json;

/// Require owner access to each appropriate initialized Journal.
#[derive(Subcommand)]
pub(super) enum Action {
    /// Record a frozen paired plan before the application receives its task.
    Admit {
        /// Approved JSON plan, or a dash for stdin.
        file: PathBuf,
    },
    /// Admit a separately approved comparison for one public Finding.
    AdmitForFinding {
        /// Exact Finding identifier in the origin Journal.
        finding_id: String,
        /// Exact revision of the independent violation.
        revision: String,
        /// Frozen JSON plan, or a dash for stdin.
        file: PathBuf,
    },
    /// Bind two independently checked results from one authorized arm.
    Bind {
        /// Previously admitted experiment.
        id: Uuid,
        /// Exact check IDs, or a dash for stdin.
        file: PathBuf,
    },
    /// Read the original approval and any retained arm bindings.
    Read {
        /// Previously admitted experiment.
        id: Uuid,
    },
    /// Seal authorized retained results in the original Finding Journal.
    Publish {
        /// Comparison previously admitted for the exact public Finding.
        id: Uuid,
        /// Approve the verified memory change and actual answers for display.
        /// Supply the JSON pointer to the one task-input text field to publish.
        #[arg(long, value_name = "JSON_POINTER")]
        recovery_task_text: Option<String>,
    },
    /// Withdraw a sealed comparison from the Workbench.
    Withdraw {
        /// Published comparison identifier.
        id: Uuid,
        /// Exact published result revision.
        revision: String,
    },
}

impl Action {
    /// Dispatch owner-only operations through Core.
    ///
    /// # Errors
    /// Reports invalid evidence, missing owner configuration, or storage errors.
    pub(super) fn run(self) -> Result<(), Box<dyn Error>> {
        tokio::runtime::Runtime::new()?.block_on(async {
            let value = match self {
                Self::Read { id } => {
                    let control = env::var("DATABASE_URL")?;
                    serde_json::to_value(ExperimentAdministration::read(&control, id).await?)?
                }
                Self::Admit { file } => {
                    let owner = connect_arms().await?;
                    serde_json::to_value(owner.admit(read_json(&file)?).await?)?
                }
                Self::AdmitForFinding {
                    finding_id,
                    revision,
                    file,
                } => {
                    let origin = env::var("MEMSCOPE_FINDING_DATABASE_URL")?;
                    let owner = connect_arms().await?;
                    serde_json::to_value(
                        owner
                            .admit_for_finding(&origin, &finding_id, &revision, read_json(&file)?)
                            .await?,
                    )?
                }
                Self::Bind { id, file } => {
                    let owner = connect_arms().await?;
                    serde_json::to_value(owner.bind(id, read_json(&file)?).await?)?
                }
                Self::Publish {
                    id,
                    recovery_task_text,
                } => {
                    let origin = env::var("MEMSCOPE_FINDING_DATABASE_URL")?;
                    let owner = connect_arms().await?;
                    serde_json::to_value(
                        owner
                            .publish(&origin, id, recovery_task_text.as_deref())
                            .await?,
                    )?
                }
                Self::Withdraw { id, revision } => {
                    let origin = env::var("MEMSCOPE_FINDING_DATABASE_URL")?;
                    ExperimentAdministration::withdraw(&origin, id, &revision).await?;
                    return Ok(());
                }
            };
            println!("{}", serde_json::to_string(&value)?);
            Ok(())
        })
    }
}

/// Load the two private owner connections outside the Target and Workbench.
async fn connect_arms() -> Result<ExperimentAdministration, Box<dyn Error>> {
    let control = env::var("DATABASE_URL")?;
    let treatment = env::var("MEMSCOPE_TREATMENT_DATABASE_URL")?;
    Ok(ExperimentAdministration::connect(&control, &treatment).await?)
}
