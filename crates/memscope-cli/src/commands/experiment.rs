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
}

impl Action {
    /// Dispatch owner-only operations through Core.
    ///
    /// # Errors
    /// Reports invalid evidence, missing owner configuration, or storage errors.
    pub(super) fn run(self) -> Result<(), Box<dyn Error>> {
        let control = env::var("DATABASE_URL")?;
        tokio::runtime::Runtime::new()?.block_on(async {
            let value = match self {
                Self::Read { id } => {
                    serde_json::to_value(ExperimentAdministration::read(&control, id).await?)?
                }
                Self::Admit { file } => {
                    let owner = ExperimentAdministration::connect(
                        &control,
                        &env::var("MEMSCOPE_TREATMENT_DATABASE_URL")?,
                    )
                    .await?;
                    serde_json::to_value(owner.admit(read_json(&file)?).await?)?
                }
                Self::Bind { id, file } => {
                    let owner = ExperimentAdministration::connect(
                        &control,
                        &env::var("MEMSCOPE_TREATMENT_DATABASE_URL")?,
                    )
                    .await?;
                    serde_json::to_value(owner.bind(id, read_json(&file)?).await?)?
                }
            };
            println!("{}", serde_json::to_string(&value)?);
            Ok(())
        })
    }
}
