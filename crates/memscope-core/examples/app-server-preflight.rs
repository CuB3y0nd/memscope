//! Verify the offline Analyst connection without sending a model Turn.

use memscope_core::analyst::{AnalystRuntime, AppServer, AppServerError};
use serde_json::{Value, json};
use std::{error::Error, io, path::PathBuf};
use thiserror::Error as ThisError;
use tokio::process::{ChildStdin, ChildStdout};
use uuid::Uuid;

/// A bounded preflight failure without raw peer-provided messages.
#[derive(Debug, ThisError)]
enum PreflightError {
    /// The App Server rejected or failed an operation.
    #[error(transparent)]
    AppServer(#[from] AppServerError),
    /// A preflight invariant did not hold.
    #[error(transparent)]
    Check(#[from] io::Error),
}

/// Fail an acceptance check without printing raw App Server messages.
fn require(condition: bool, message: &'static str) -> io::Result<()> {
    if condition {
        Ok(())
    } else {
        Err(io::Error::other(message))
    }
}

/// Verify a logged-out ephemeral Thread and return only the permitted tool result.
async fn verify(
    client: &mut AppServer<ChildStdout, ChildStdin>,
    approved_run: String,
    approved_through: String,
    outside_grant_run: String,
) -> Result<Value, PreflightError> {
    // This check never starts a turn or uses an account. Stop if the peer
    // reports either kind of activity, even during the final stream drain.
    client.on_notification(|method, _| {
        !method.starts_with("turn/") && !method.starts_with("account/") && method != "error"
    });
    let info = client
        .request(
            "initialize",
            &json!({"clientInfo": {"name": "memscope-check", "version": "1"}}),
        )
        .await?;
    require(
        info["userAgent"]
            .as_str()
            .is_some_and(|agent| agent.contains("0.174.0")),
        "App Server did not report the pinned version",
    )?;
    client.notify("initialized", &json!({})).await?;

    let account = client.request("account/read", &json!({})).await?;
    require(
        account.get("account") == Some(&Value::Null),
        "offline App Server returned unexpected account data",
    )?;
    let result = client
        .request(
            "thread/start",
            &json!({
                "ephemeral": true,
                "sandbox": "read-only",
                "approvalPolicy": "never",
                "cwd": "/work"
            }),
        )
        .await?;
    let thread = &result["thread"];
    require(
        thread["ephemeral"] == true,
        "App Server did not create an ephemeral Thread",
    )?;
    let thread_id = thread["id"]
        .as_str()
        .filter(|id| !id.is_empty())
        .ok_or_else(|| io::Error::other("App Server did not return a Thread ID"))?;
    let inventory = client
        .request(
            "mcpServerStatus/list",
            &json!({
                "threadId": thread_id,
                "serverName": "memscope",
                "detail": "toolsAndAuthOnly"
            }),
        )
        .await?;
    require(
        inventory.get("nextCursor") == Some(&Value::Null)
            && inventory["data"].as_array().is_some_and(|servers| {
                let [server] = servers.as_slice() else {
                    return false;
                };
                server["name"] == "memscope"
                    && server["tools"].as_object().is_some_and(|tools| {
                        tools.len() == 1 && tools.contains_key("inspect_evidence")
                    })
            }),
        "App Server did not expose exactly the permitted Journal tool",
    )?;
    let Value::Object(mut evidence) = client
        .request(
            "mcpServer/tool/call",
            &json!({
                "threadId": thread_id,
                "server": "memscope",
                "tool": "inspect_evidence",
                "arguments": {"reference": {
                    "kind": "run", "run_id": approved_run, "through": approved_through
                }}
            }),
        )
        .await?
    else {
        return Err(io::Error::other("App Server returned an invalid Journal tool result").into());
    };
    require(
        evidence.get("isError") == Some(&Value::Bool(false)),
        "App Server did not return a successful Journal tool result",
    )?;
    for reference in [
        json!({"kind": "run", "run_id": approved_run}),
        json!({"kind": "run", "run_id": outside_grant_run, "through": approved_through}),
    ] {
        let denied = client
            .request(
                "mcpServer/tool/call",
                &json!({
                    "threadId": thread_id,
                    "server": "memscope",
                    "tool": "inspect_evidence",
                    "arguments": {"reference": reference}
                }),
            )
            .await;
        match denied {
            Err(AppServerError::Rejected { code: -32601 }) => {}
            Err(error) => return Err(error.into()),
            Ok(_) => {
                return Err(io::Error::other(
                    "App Server read evidence outside the exact task and Journal position grant",
                )
                .into());
            }
        }
    }
    evidence
        .remove("structuredContent")
        .ok_or_else(|| io::Error::other("App Server omitted the Journal result").into())
}

/// Run the bounded offline preflight through the product Analyst runtime.
#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn Error + Send + Sync>> {
    let mut arguments = std::env::args_os().skip(1);
    let relay = arguments
        .next()
        .map(PathBuf::from)
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing Journal relay path"))?;
    let image = arguments
        .next()
        .and_then(|value| value.into_string().ok())
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing local image ID"))?;
    let attempt = arguments
        .next()
        .and_then(|value| value.to_str().and_then(|value| Uuid::parse_str(value).ok()))
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing valid attempt ID"))?;
    let mut required = |reason| {
        arguments
            .next()
            .and_then(|value| value.into_string().ok())
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, reason))
    };
    let approved_run = required("missing approved fixture run")?;
    let approved_through = required("missing approved Journal position")?;
    let outside_grant_run = required("missing outside-grant fixture run")?;
    require(arguments.next().is_none(), "unexpected preflight argument")?;
    require(
        approved_run != outside_grant_run,
        "fixture runs must differ",
    )?;
    let evidence = AnalystRuntime::new(&image, attempt)?
        .run(&relay, move |client| {
            Box::pin(verify(
                client,
                approved_run,
                approved_through,
                outside_grant_run,
            ))
        })
        .await?;
    serde_json::to_writer(io::stdout().lock(), &evidence)?;
    Ok(())
}
