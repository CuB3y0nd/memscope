//! Bound experiment requests to two separately provisioned Journal connections.

use std::env;

use memscope_core::experiments::{BindArm, ExperimentAdministration, ExperimentPlan};
use memscope_protocol::finding::FindingRef;
use serde::Deserialize;
use serde_json::{Value, to_value};
use uuid::Uuid;

use super::Failure;

/// Private comparisons and approved publications share the same independent checks.
#[derive(Deserialize)]
#[serde(
    rename_all = "snake_case",
    tag = "method",
    content = "params",
    deny_unknown_fields
)]
pub(super) enum Request {
    /// Freeze the plan before executing the application.
    Admit {
        /// Frozen workload with regression obligations.
        plan: Box<ExperimentPlan>,
        /// Exact public Finding if publication is intended.
        finding: Option<FindingRef>,
        /// Exact application field holding each reviewed task.
        task_pointer: Option<String>,
    },
    /// Attach verified outcomes of a single arm.
    Bind {
        /// Admitted experiment identity.
        id: Uuid,
        /// Sealed evidence from one experiment arm.
        binding: Box<BindArm>,
    },
    /// Report failing obligations on the origin without publishing either arm.
    ReportStops {
        /// Admitted experiment identity.
        id: Uuid,
        /// Owner-approved task field for comparable failed answers.
        release_task_text: Option<String>,
        /// Separate opt-in for exact input and annotation on the affected answers.
        #[serde(default)]
        release_affected_inputs: bool,
    },
    /// Retain a known local stop before independent verification was dispatched.
    StopExecution {
        /// Exact public Finding.
        finding: FindingRef,
        /// Admitted experiment that stopped.
        id: Uuid,
        /// The qualified local reason.
        reason: memscope_core::experiments::LocalExecutionStop,
    },
    /// Read the retained plan and checks.
    Read(Uuid),
    /// Resolve bounded original sources from the two admitted answer checks.
    AnswerSources {
        /// Admitted experiment.
        id: Uuid,
        /// Control's pending affected task check.
        control_job: String,
        /// Treatment's pending affected task check.
        treatment_job: String,
    },
    /// Make exactly the approved evidence visible.
    Publish {
        /// Admitted experiment identity.
        id: Uuid,
        /// Optional approved task text for the comparison page.
        recovery_task_text: Option<String>,
    },
    /// Withdraw an exact revision without reviving another one.
    Withdraw {
        /// Admitted experiment identity.
        id: Uuid,
        /// Immutable publication revision.
        revision: String,
    },
}

impl Request {
    /// Resolve credentials exclusively from the owner supervisor.
    pub(super) async fn run(self, database: &str) -> Result<Value, Failure> {
        let origin = || env::var("MEMSCOPE_FINDING_DATABASE_URL");
        let arms = || async {
            Ok::<_, Failure>(
                ExperimentAdministration::connect(
                    database,
                    &env::var("MEMSCOPE_TREATMENT_DATABASE_URL")?,
                )
                .await?,
            )
        };
        Ok(match self {
            Self::Admit {
                plan,
                finding: Some(reference),
                task_pointer,
            } => to_value(
                arms()
                    .await?
                    .admit_for_finding(
                        &origin()?,
                        &reference.id,
                        &reference.revision,
                        *plan,
                        task_pointer.as_deref(),
                    )
                    .await?,
            )?,
            Self::Admit {
                plan,
                finding: None,
                ..
            } => to_value(arms().await?.admit(*plan).await?)?,
            Self::Bind { id, binding } => to_value(arms().await?.bind(id, *binding).await?)?,
            Self::ReportStops {
                id,
                release_task_text,
                release_affected_inputs,
            } => {
                serde_json::json!({"reasons":arms().await?.report_stops(&origin()?, id, release_task_text.as_deref(), release_affected_inputs).await?})
            }
            Self::StopExecution {
                finding,
                id,
                reason,
            } => serde_json::json!({
                "retry": memscope_core::experiments::stop_execution(database, &finding, id, reason).await?
            }),
            Self::Read(id) => to_value(ExperimentAdministration::read(database, id).await?)?,
            Self::AnswerSources {
                id,
                control_job,
                treatment_job,
            } => {
                serde_json::json!({"sources": arms().await?.answer_sources(
                    &origin()?, id, &control_job, &treatment_job
                ).await?})
            }
            Self::Publish {
                id,
                recovery_task_text,
            } => to_value(
                arms()
                    .await?
                    .publish(&origin()?, id, recovery_task_text.as_deref())
                    .await?,
            )?,
            Self::Withdraw { id, revision } => {
                to_value(ExperimentAdministration::withdraw(&origin()?, id, &revision).await?)?
            }
        })
    }
}
