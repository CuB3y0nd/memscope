//! Executor-only repair API. This process has no way to approve its own change.

use super::Failure;
use memscope_core::repairs::{
    self, ApplicationReceipt, PrepareRecheck, RecheckRequest, RepairTarget,
};
use serde::Deserialize;
use serde_json::{Value, to_value};
use std::env;
use uuid::Uuid;

/// Requests issued by the trusted provisioning and execution supervisor.
#[derive(Deserialize)]
#[serde(
    rename_all = "snake_case",
    tag = "method",
    content = "params",
    deny_unknown_fields
)]
pub(super) enum Request {
    /// Enroll one stopped target against its verified publication.
    RegisterTarget {
        /// Exact publication qualifying this target.
        comparison: memscope_protocol::experiment::ExperimentRef,
        /// Independent registration of a quiescent copy.
        target: RepairTarget,
    },
    /// Claim once against a fresh Journal before mutation.
    Claim {
        /// The experiment whose replacement was approved.
        experiment: Uuid,
        /// Immutable publication revision.
        revision: String,
        /// Independent registration of a quiescent copy.
        target: Uuid,
    },
    /// Reauthorize the exact staged promotion immediately before the native exchange.
    AuthorizePromotion {
        /// The single in-progress application returned by claim.
        application_id: Uuid,
    },
    /// Record a native result including uncertain outcomes.
    Record(Box<ApplicationReceipt>),
    /// Freeze the post-commit obligations.
    PrepareRecheck(Box<PrepareRecheck>),
    /// Bind fresh evidence under the same independent requirements.
    Recheck(Box<RecheckRequest>),
    /// Close the incomplete post-commit attempt without allowing another write.
    InterruptRecheck(Uuid),
}

impl Request {
    /// Keep the disposable target and production credentials out of web requests.
    pub(super) async fn run(self, origin: &str) -> Result<Value, Failure> {
        let fresh = || env::var("MEMSCOPE_RECHECK_DATABASE_URL");
        Ok(match self {
            Self::RegisterTarget { comparison, target } => {
                to_value(repairs::register_target(origin, comparison, target).await?)?
            }
            Self::Claim {
                experiment,
                revision,
                target,
            } => to_value(
                repairs::claim(origin, &fresh()?, experiment, revision.parse()?, target).await?,
            )?,
            Self::AuthorizePromotion { application_id } => {
                repairs::authorize_promotion(origin, application_id).await?;
                serde_json::json!({"state": "applying"})
            }
            Self::Record(receipt) => {
                to_value(repairs::record(origin, fresh().ok().as_deref(), *receipt).await?)?
            }
            Self::PrepareRecheck(input) => {
                to_value(repairs::prepare_recheck(origin, &fresh()?, *input).await?)?
            }
            Self::InterruptRecheck(id) => {
                repairs::interrupt_recheck(origin, id).await?;
                serde_json::json!({"interrupted": true})
            }
            Self::Recheck(input) => to_value(repairs::recheck(origin, &fresh()?, *input).await?)?,
        })
    }
}
