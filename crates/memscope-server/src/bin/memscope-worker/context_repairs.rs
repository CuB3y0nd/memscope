//! Owner-only context experiment registration and execution receipts.

use memscope_core::experiments::context;
use memscope_protocol::context_repair::ContextRepairRegistration;
use serde::Deserialize;
use uuid::Uuid;

use super::Failure;

/// One bounded private operation on an exact context experiment.
#[derive(Deserialize)]
#[serde(
    rename_all = "snake_case",
    tag = "method",
    content = "params",
    deny_unknown_fields
)]
pub(super) enum Request {
    /// Publish an offer without approving it.
    Register(ContextRepairRegistration),
    /// Approve one offer after the owner selected automatic repair at launch.
    Approve {
        /// Exact undecided experiment authorized by the launch choice.
        experiment_id: Uuid,
    },
    /// Claim an approved offer once.
    Begin {
        /// Exact approved experiment to claim.
        experiment_id: Uuid,
    },
    /// Record the isolated terminal result.
    Complete {
        /// Exact running experiment.
        experiment_id: Uuid,
        /// Whether the isolated task produced an answer.
        success: bool,
        /// Actual repaired answer on success.
        answer: Option<String>,
        /// Operator-safe failure detail on failure.
        detail: Option<String>,
    },
}

/// Execute the selected operation and return its public experiment state.
pub(super) async fn run(request: Request, database: &str) -> Result<serde_json::Value, Failure> {
    match request {
        Request::Register(registration) => Ok(serde_json::to_value(
            context::register(database, registration).await?,
        )?),
        Request::Approve { experiment_id } => {
            context::approve(database, experiment_id).await?;
            Ok(serde_json::json!({}))
        }
        Request::Begin { experiment_id } => Ok(serde_json::to_value(
            context::begin(database, experiment_id).await?,
        )?),
        Request::Complete {
            experiment_id,
            success,
            answer,
            detail,
        } => {
            context::complete(database, experiment_id, success, answer, detail).await?;
            Ok(serde_json::json!({}))
        }
    }
}
