//! Verify the offline Analyst connection without sending a model Turn.

use memscope_analyst::{AppServer, AppServerError};
use serde_json::{Value, json};
use std::{error::Error, io, os::fd::AsFd, time::Duration};
use tokio::io::{AsyncRead, AsyncWrite};

/// Maximum encoded frame size for this scoped evidence test.
const MAX_FRAME: usize = 16 * 1024;
/// Deadline per operation, independent of the runtime's model or Turn budget.
const OPERATION_TIMEOUT: Duration = Duration::from_secs(20);

/// Fail an acceptance check without printing raw App Server messages.
fn require(condition: bool, message: &'static str) -> io::Result<()> {
    if condition {
        Ok(())
    } else {
        Err(io::Error::other(message))
    }
}

/// Verify the permitted immutable context and deny a different one in the same source.
async fn verify(
    client: &mut AppServer<impl AsyncRead + Unpin, impl AsyncWrite + Unpin>,
    source: &str,
    event: &str,
    denied_event: &str,
) -> Result<Value, Box<dyn Error>> {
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
                        tools.len() == 1 && tools.contains_key("trace_memory_sources")
                    })
            }),
        "App Server did not expose exactly the permitted Journal tool",
    )?;
    let Value::Object(mut trace) = client
        .request(
            "mcpServer/tool/call",
            &json!({
                "threadId": thread_id,
                "server": "memscope",
                "tool": "trace_memory_sources",
                "arguments": {"source_id": source, "event_id": event}
            }),
        )
        .await?
    else {
        return Err(io::Error::other("App Server returned an invalid Journal tool result").into());
    };
    require(
        trace.get("isError") == Some(&Value::Bool(false)),
        "App Server did not return a successful Journal tool result",
    )?;
    let denied = client
        .request(
            "mcpServer/tool/call",
            &json!({
                "threadId": thread_id,
                "server": "memscope",
                "tool": "trace_memory_sources",
                "arguments": {"source_id": source, "event_id": denied_event}
            }),
        )
        .await;
    match denied {
        Err(AppServerError::Rejected { code: -32601 }) => {}
        Err(error) => return Err(error.into()),
        Ok(_) => {
            return Err(io::Error::other("App Server exposed another recorded task").into());
        }
    }
    trace
        .remove("structuredContent")
        .ok_or_else(|| io::Error::other("App Server omitted the Journal result").into())
}

/// Read and write the App Server wire over the launcher's inherited socket.
#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn Error>> {
    let [source, event, denied_event]: [String; 3] = Vec::from_iter(std::env::args().skip(1))
        .try_into()
        .map_err(|_| io::Error::other("Expected source, event, and denied event IDs"))?;
    let socket =
        std::os::unix::net::UnixStream::from(std::io::stdin().as_fd().try_clone_to_owned()?);
    socket.set_nonblocking(true)?;
    let socket = tokio::net::UnixStream::from_std(socket)?;
    let (input, output) = socket.into_split();
    let mut client = AppServer::new(input, output, OPERATION_TIMEOUT, MAX_FRAME);
    let trace = verify(&mut client, &source, &event, &denied_event).await?;
    client.finish().await?;
    serde_json::to_writer(io::stdout().lock(), &trace)?;
    Ok(())
}
