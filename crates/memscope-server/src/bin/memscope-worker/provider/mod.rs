//! One signed-in transport for account discovery, independent reviews and
//! investigations. Only an authorized, single-use investigation can route tool calls through MCP.

mod models;
mod relay;
mod turn;

use std::env;
use std::io;
use std::path::Path;
use std::time::Duration;

use memscope_core::analyst::{AnalystRuntime, AppServer};
use memscope_core::operations;
use memscope_protocol::operations::{AccountModel, ModelProfile};
use memscope_server::InvestigationMcp;
use serde::Deserialize;
use serde_json::{Value, json};
use tokio::process::{ChildStdin, ChildStdout};
use uuid::Uuid;

use super::Failure;

/// The same bounded stdio connection is used for discovery and Turns.
type Client = AppServer<ChildStdout, ChildStdin>;

/// Private requests cannot specify a server address, tool set, command,
/// credentials or a Finding. Core resolves those from the reservation.
#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(super) enum Request {
    /// Automatic work must consume one exact Journal reservation.
    Reserved {
        /// Durable local identity of the pending receipt.
        attempt: Uuid,
        /// Present only for an independent, tool-free judgment.
        review: Option<Review>,
    },
    /// A separately initiated, offline benchmark evaluation, with no Journal.
    Evaluation {
        /// Explicit model choice for the experiment.
        profile: ModelProfile,
        /// Operator-selected local timeout.
        seconds: u32,
        /// Bounded synthetic or public evidence and a response schema.
        review: Review,
    },
}

/// Reviewer context is supplied by a trusted evaluator and never by an Analyst.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Review {
    /// Trusted evaluation task, isolated from the observation.
    instructions: String,
    /// Evidence as untrusted data.
    input: String,
    /// Restricted structured output.
    schema: Value,
}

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

impl Request {
    /// Resolve privileges before creating a guest and never retry a used grant.
    pub(super) async fn run(self, database: Option<&str>) -> Result<Value, Failure> {
        let (attempt, profile, seconds, review, session) = match self {
            Self::Reserved { attempt, review } => {
                let grant =
                    operations::take_turn(database.ok_or("missing Journal")?, attempt, "codex")
                        .await?;
                if grant.investigation.is_some() == review.is_some() {
                    return Err("work does not match the reserved role".into());
                }
                let session = if let Some(investigation) = grant.investigation {
                    let native = env::var_os("MEMSCOPE_NATIVE_REGISTRATION");
                    Some(
                        InvestigationMcp::open(
                            investigation.finding,
                            investigation.round,
                            Path::new("memscope-capture.json"),
                            native.as_deref().map(Path::new),
                        )
                        .await
                        .map_err(io::Error::other)?,
                    )
                } else {
                    None
                };
                (attempt, grant.profile, grant.seconds, review, session)
            }
            Self::Evaluation {
                profile,
                seconds,
                review,
            } if database.is_none() => (Uuid::new_v4(), profile, seconds, Some(review), None),
            Self::Evaluation { .. } => {
                return Err("detached evaluation cannot use a Journal".into());
            }
        };
        if !profile.valid() || !(1..=900).contains(&seconds) {
            return Err("invalid model profile or deadline".into());
        }
        let duration = Duration::from_secs(u64::from(seconds));
        isolated(
            attempt,
            session,
            Operation::Turn {
                profile,
                duration,
                review,
            },
        )
        .await
    }
}

/// Keep Kimi choices available when Codex is not configured for this launch.
pub(super) async fn refresh(database: &str) -> Result<Value, Failure> {
    let mut models = models::kimi_models();
    if env::var_os("MEMSCOPE_ANALYST_IMAGE").is_some()
        && let Ok(value) = isolated(Uuid::new_v4(), None, Operation::Catalog).await
        && let Ok(codex) = serde_json::from_value::<Vec<AccountModel>>(value)
    {
        models.extend(codex);
    }
    operations::store_models(database, &models).await?;
    Ok(json!({"count":models.len()}))
}

/// Resolve both the guest image and socket paths exclusively on the host.
async fn isolated(
    attempt: Uuid,
    mcp: Option<InvestigationMcp>,
    operation: Operation,
) -> Result<Value, Failure> {
    let image = env::var("MEMSCOPE_ANALYST_IMAGE")?;
    let relay = relay::ProviderRelay::open()?;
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
