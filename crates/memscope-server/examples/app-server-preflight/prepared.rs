//! Check real Journal evidence through the same MCP bridge as a subscribed Turn.
//! Script the server envelopes here so no model, login or external call is needed.

use std::path::Path;

use memscope_server::{InvestigationBridge, InvestigationMcp};
use serde_json::{Value, json};

use super::{FindingRef, PreflightError, io, require};

/// Make each call as a different RPC in a single admitted Turn.
async fn call(
    bridge: &mut InvestigationBridge,
    name: &str,
    arguments: Value,
) -> Result<Value, PreflightError> {
    let params = json!({
        "tool": name, "arguments": arguments, "callId": uuid::Uuid::new_v4(),
        "threadId":"active", "turnId":"one"
    });
    let result = bridge.dispatch("active", "one", &params).await?;
    require(
        bridge.dispatch("active", "one", &params).await.is_err(),
        "replayed RPC was accepted",
    )?;
    let item = result["contentItems"][0]["text"]
        .as_str()
        .ok_or_else(|| io::Error::other("missing evidence response"))?;
    serde_json::from_str(item).map_err(|_| io::Error::other("unreadable evidence response").into())
}

/// Validate denied and successful calls with one shared evidence budget.
pub(super) async fn run(finding: FindingRef) -> Result<Value, PreflightError> {
    let session = InvestigationMcp::open(finding, 1, Path::new("memscope-capture.json"), None)
        .await
        .map_err(io::Error::other)?;
    let (mut bridge, context) = InvestigationBridge::connect(session).await?;
    require(bridge.declarations().len() == 3, "unexpected tool set")?;
    let startup = json!({"tool":"investigation_context","arguments":{},"threadId":"active","turnId":"one","callId":"initial"});
    require(
        bridge.dispatch("active", "one", &startup).await.is_err(),
        "accepted a repeated model request for the preloaded context",
    )?;
    let field = json!({"question":"What was committed?","kind":"stored_memory"});
    let params = json!({"tool":"read_linked_evidence","arguments":field,"threadId":"active","turnId":"one","callId":"test"});
    require(
        bridge.dispatch("active", "two", &params).await.is_err(),
        "accepted a sibling Turn",
    )?;
    let read = call(&mut bridge, "read_linked_evidence", field.clone()).await?;
    let repeat = call(&mut bridge, "read_linked_evidence", field).await?;
    require(
        repeat["reads_left"]
            .as_u64()
            .zip(read["reads_left"].as_u64())
            .is_some_and(|(remaining, before)| remaining + 1 == before),
        "the repeat bypassed the read budget",
    )?;
    let review = call(
        &mut bridge,
        "read_published_result",
        json!({
            "question":"What did the independent review establish?", "result":{"kind":"review"}
        }),
    )
    .await?;
    let date = call(
        &mut bridge,
        "read_linked_evidence",
        json!({"question":"Which reference date was submitted?","kind":"extraction_date"}),
    )
    .await?;
    let invalid = call(&mut bridge, "submit_hypothesis",json!({
        "hypothesis":"A booking was inferred.", "affected_task":"What is the booking status?",
        "normal_task":"What was the destination?", "prediction":"Only the control claims a booking.",
        "citations":[77]
    })).await?;
    require(
        invalid["error"] == "invalid_evidence_request",
        "accepted a fabricated citation",
    )?;
    Ok(json!({
        "finding": context["finding"],
        "read": read["passage"],
        "repeat": repeat["passage"],
        "review": review["passage"],
        "date": date["passage"],
    }))
}
