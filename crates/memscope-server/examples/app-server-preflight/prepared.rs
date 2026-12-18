//! Verify the real private transport over a single, disposable Unix socket.

use std::os::unix::fs::PermissionsExt;
use std::path::Path;

use memscope_server::InvestigationMcp;
use tokio::net::UnixListener;
use tokio::task::JoinSet;

use super::*;

/// Accept discovery and tool connections for the same protected investigation.
/// Only the socket is mounted. The test launcher owns the private directory.
pub(super) async fn run(
    image: &str,
    attempt: Uuid,
    relay: PathBuf,
    finding: FindingRef,
) -> Result<Value, Box<dyn Error + Send + Sync>> {
    let session = InvestigationMcp::open(finding, Path::new("memscope-capture.json"), None).await?;
    let directory = relay
        .parent()
        .ok_or_else(|| io::Error::other("missing private directory"))?;
    require(
        std::fs::metadata(directory)?.permissions().mode() & 0o077 == 0,
        "Analyst socket must be inside a private test directory",
    )?;
    let listener = UnixListener::bind(&relay)?;
    std::fs::set_permissions(&relay, std::fs::Permissions::from_mode(0o666))?;
    let operation = AnalystRuntime::new(image, attempt)?
        .run(&relay, |client| Box::pin(verify_prepared(client)));
    tokio::pin!(operation);
    let mut streams = JoinSet::new();
    let result = loop {
        tokio::select! {
            result = &mut operation => break result,
            Some(_) = streams.join_next(), if !streams.is_empty() => {},
            connection = listener.accept(), if streams.len() < 4 => {
                let (stream, _) = connection?;
                let (read, write) = stream.into_split();
                let mcp = session.clone();
                streams.spawn(mcp.serve(read, write));
            }
        }
    };
    streams.shutdown().await;
    std::fs::remove_file(&relay)?;
    Ok(result?)
}

/// Exercise the private prepared-Finding MCP surface. No model or Target is contacted.
async fn verify_prepared(
    client: &mut AppServer<ChildStdout, ChildStdin>,
) -> Result<Value, PreflightError> {
    let tools = &[
        "investigation_context",
        "read_linked_evidence",
        "read_published_result",
        "submit_hypothesis",
    ];
    let id = offline_thread(client, tools).await?;
    let context =
        verified_evidence(read_tool(client, &id, "investigation_context", json!({})).await?)?;
    let field = json!({"question":"What was committed?","kind":"stored_memory"});
    let read =
        verified_evidence(read_tool(client, &id, "read_linked_evidence", field.clone()).await?)?;
    // Force a second Thread to request the same field within one authorized
    // investigation. It must consume one shared read and receive only a handle.
    let other = start_thread(client, tools).await?;
    require(id != other, "App Server reused an ephemeral Thread")?;
    let repeat =
        verified_evidence(read_tool(client, &other, "read_linked_evidence", field).await?)?;
    require(
        repeat["reads_left"]
            .as_u64()
            .zip(read["reads_left"].as_u64())
            .is_some_and(|(remaining, before)| remaining + 1 == before),
        "The second Thread did not use the shared read budget",
    )?;
    let review = verified_evidence(
        read_tool(
            client,
            &id,
            "read_published_result",
            json!({
                "question":"What did the independent review establish?", "result":{"kind":"review"}
            }),
        )
        .await?,
    )?;
    let invalid = read_tool(
        client,
        &id,
        "submit_hypothesis",
        json!({
            "hypothesis":"A booking was inferred.", "test":"Compare the two copies.",
            "prediction":"Only the control claims a booking.", "citations":[77]
        }),
    )
    .await?;
    require(
        invalid["isError"] == true
            && invalid["structuredContent"]["error"] == "invalid_evidence_request",
        "The peer could cite a passage it had not read",
    )?;
    Ok(
        json!({"finding":context["finding"],"read":read["passage"],"repeat":repeat["passage"],"review":review["passage"]}),
    )
}
