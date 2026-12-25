//! One signed-in transport for account discovery, independent reviews and
//! investigations. Only an authorized, single-use investigation can route tool calls through MCP.

mod models;
mod turn;

use std::env;
use std::io;
use std::time::Duration;

use memscope_core::analyst::{AnalystRuntime, AppServer};
use memscope_protocol::operations::{AccountModel, ModelProfile};
use memscope_server::InvestigationMcp;
use serde_json::{Value, json};
use tokio::process::{ChildStdin, ChildStdout};
use uuid::Uuid;

use super::{Failure, Review, Turn, relay::ProviderRelay};

/// The same bounded stdio connection is used for discovery and Turns.
type Client = AppServer<ChildStdout, ChildStdin>;

/// A new App Server process handles one operation, never a shared chat history.
enum Operation {
    Catalog,
    Turn {
        profile: ModelProfile,
        duration: Duration,
        review: Option<Review>,
    },
    #[cfg(test)]
    Preflight,
}

/// Run one admitted App Server turn.
pub(super) async fn run(turn: Turn) -> Result<Value, Failure> {
    isolated(
        turn.attempt,
        turn.investigation,
        Operation::Turn {
            profile: turn.profile,
            duration: turn.deadline,
            review: turn.review,
        },
    )
    .await
}

/// Read the visible text models from the signed-in App Server.
pub(super) async fn catalog() -> Result<Vec<AccountModel>, Failure> {
    let value = isolated(Uuid::new_v4(), None, Operation::Catalog).await?;
    Ok(serde_json::from_value(value)?)
}

/// Resolve both the guest image and socket paths exclusively on the host.
async fn isolated(
    attempt: Uuid,
    mcp: Option<InvestigationMcp>,
    operation: Operation,
) -> Result<Value, Failure> {
    let image = env::var("MEMSCOPE_ANALYST_IMAGE")?;
    let relay = ProviderRelay::open(&["chatgpt.com"])?;
    let deadline = match &operation {
        Operation::Turn { duration, .. } => *duration,
        _ => Duration::from_secs(15),
    };
    let runtime = AnalystRuntime::new(&image, attempt)?.with_subscription(deadline);
    runtime
        .run(&relay.provider, move |rpc| {
            Box::pin(session(rpc, operation, mcp))
        })
        .await
        .map_err(|e| {
            use std::error::Error;
            let mut message = e.to_string();
            if let Some(reason) = e.source() {
                message.push_str(" / ");
                message.push_str(&reason.to_string());
            }
            message.into()
        })
}

/// Verify the active account without exposing its identity to tools or logs.
async fn session(
    rpc: &mut Client,
    operation: Operation,
    mcp: Option<InvestigationMcp>,
) -> io::Result<Value> {
    rpc.on_notification(|name, _| !name.starts_with("turn/"));
    rpc.request(
        "initialize",
        &json!({"capabilities":{"experimentalApi":true},"clientInfo":{"name":"memscope","version":env!("CARGO_PKG_VERSION")}}),
    )
    .await
    .map_err(io::Error::other)?;
    rpc.notify("initialized", &json!({}))
        .await
        .map_err(io::Error::other)?;
    let account = rpc
        .request("account/read", &json!({"refreshToken":false}))
        .await
        .map_err(io::Error::other)?;
    if account["account"]["type"] != "chatgpt" {
        return Err(io::Error::other("a ChatGPT subscription is required"));
    }
    if matches!(operation, Operation::Catalog) {
        return Ok(json!(models::list_models(rpc).await?));
    }
    let limits = rpc
        .request("account/rateLimits/read", &json!({}))
        .await
        .map_err(io::Error::other)?;
    let quota = &limits["rateLimits"];
    if !quota.is_object()
        || (["primary", "secondary"].iter().any(|slot| {
            quota[*slot]["usedPercent"]
                .as_f64()
                .is_some_and(|percent| percent >= 100.0)
        }) && quota["credits"]["hasCredits"] != true
            && quota["credits"]["unlimited"] != true)
    {
        return Err(io::Error::other("no available account allowance"));
    }
    match operation {
        Operation::Turn {
            profile,
            duration,
            review,
        } => turn::run(rpc, profile, duration, review, mcp).await,
        Operation::Catalog => unreachable!(),
        #[cfg(test)]
        Operation::Preflight => {
            let model = "gpt-6.1-terra";
            let models = models::list_models(rpc).await?;
            memscope_core::analyst::start_thread(
                rpc,
                memscope_core::analyst::ThreadProfile::Isolated {
                    model,
                    instructions: "No inference.",
                    tools: &[],
                },
            )
            .await
            .map_err(io::Error::other)?;
            Ok(
                json!({"models":models.len(),"medium":models.iter().any(|m| m.model == model && m.efforts.iter().any(|e|e=="medium"))}),
            )
        }
    }
}

/// Only account capabilities and the effective tool policy are queried.
/// This test cannot submit a Turn or connect to a Journal.
#[cfg(test)]
#[tokio::test]
#[ignore = "requires a signed-in ChatGPT account and a local Analyst image"]
async fn signed_in_without_inference() {
    let result = isolated(Uuid::new_v4(), None, Operation::Preflight)
        .await
        .unwrap();
    assert_eq!(result["medium"], true);
}
