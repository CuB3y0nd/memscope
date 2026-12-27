//! A single Codex Turn with cumulative usage and bounded interruption.
//! Only terminal structured review output or a list of tool names leaves
//! the guest. The authoritative Analyst proposal lives in the Journal.

use std::io;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use memscope_core::analyst::{ThreadProfile, start_thread};
use memscope_protocol::operations::ModelProfile;
use memscope_server::{InvestigationBridge, InvestigationMcp};
use serde_json::{Value, json};
use tokio::time::{Instant, timeout_at};

use super::{Client, Review};

/// Domain-specific goals and evidence come from MCP, never a replay scenario.
const INSTRUCTIONS: &str = "Investigate the supplied finding and starting evidence. Read only missing evidence. \
    Propose a minimal edit and two open questions answerable from the source alone. \
    Use the published review to identify the disputed facts. For multiple concerns use exact non-overlapping edits. \
    Concern 0 is the primary discrepancy. Cover every confirmed concern and preserve uncertainty where evidence is missing. \
    If needed use read_linked_evidence for one missing fact. Use only facts the evidence actually establishes. \
    In the affected task ask a neutral question for each included concern in the same request. \
    Use a recorded request if it tests every included fact neutrally. Otherwise ask without revealing the answer. \
    When revising, address the feedback without broadening the finding. \
    If repair_feedback is present, keep both supplied tasks exactly as written. \
    Use failed observations as data to improve the replacement or abstain. \
    For the normal task ask for one useful fact preserved in the source, original memory and edit. \
    Name the subject and explicitly ask in that request for only the retained fact in one short answer. \
    Prefer a separate subject in the same record if the answer would otherwise mention the disputed fact. \
    Leave required qualifications intact. Do not ask for an explanation or comparison. \
    Abstain if either task lacks support. End with one word.";

/// The bridge already fixes the Finding and cutoff. Expose the approved
/// question, evidence and citation handles in the model input.
fn investigation_input(mut context: Value) -> io::Result<String> {
    let fields = context
        .as_object_mut()
        .ok_or_else(|| io::Error::other("invalid investigation context"))?;
    fields.remove("finding");
    fields.remove("through");
    for field in ["initial_evidence", "comparisons"] {
        if fields
            .get(field)
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty)
        {
            fields.remove(field);
        }
    }
    if fields.get("review") == Some(&Value::Null) {
        fields.remove("review");
    }
    if fields.get("comparisons_truncated") == Some(&Value::Bool(false)) {
        fields.remove("comparisons_truncated");
    }
    Ok(context.to_string())
}

/// Track one ephemeral Thread. Repeated cumulative counters replace previous
/// totals. Never store reasoning, raw tool payloads or interim output.
#[derive(Default)]
struct Progress {
    turn: Option<String>,
    outcome: Option<String>,
    usage: Option<[u64; 3]>,
    tools: Vec<String>,
    proposal_recorded: bool,
    admitted: std::collections::BTreeMap<String, String>,
    answer: Option<String>,
}

impl Progress {
    /// Validate notifications against the single expected Thread and Turn,
    /// including notifications that race the response to turn/start.
    fn update(&mut self, thread: &str, analyst: bool, method: &str, event: &Value) -> bool {
        if !matches!(
            method,
            "turn/started" | "item/completed" | "thread/tokenUsage/updated" | "turn/completed"
        ) {
            return method != "model/rerouted";
        }
        let Some(id) = event["turnId"]
            .as_str()
            .or_else(|| event["turn"]["id"].as_str())
        else {
            return false;
        };
        if event["threadId"] != thread || self.turn.get_or_insert_with(|| id.into()) != id {
            return false;
        }
        match method {
            "thread/tokenUsage/updated" => {
                let total = &event["tokenUsage"]["total"];
                let [Some(input), Some(cached), Some(output)] =
                    ["inputTokens", "cachedInputTokens", "outputTokens"]
                        .map(|key| total[key].as_u64())
                else {
                    return false;
                };
                let measured = [input, cached, output];
                if cached > input
                    || self
                        .usage
                        .is_some_and(|old| old.iter().zip(measured).any(|(&a, b)| a > b))
                {
                    return false;
                }
                self.usage = Some(measured);
            }
            "item/completed" => {
                let item = &event["item"];
                match item["type"].as_str() {
                    Some("dynamicToolCall") if analyst && item["namespace"].is_null() => {
                        let Some(id) = item["id"].as_str() else {
                            return false;
                        };
                        let Some(tool) = self.admitted.remove(id) else {
                            return false;
                        };
                        if item["tool"] != tool {
                            return false;
                        }
                        self.tools.push(tool);
                    }
                    Some("agentMessage") if !analyst && item["phase"] != "commentary" => {
                        self.answer = item["text"].as_str().map(String::from);
                    }
                    Some(
                        "commandExecution"
                        | "fileChange"
                        | "webSearch"
                        | "mcpToolCall"
                        | "dynamicToolCall"
                        | "collabAgentToolCall",
                    ) => return false,
                    _ => {}
                }
            }
            "turn/completed" => {
                let Some(status) = event["turn"]["status"].as_str() else {
                    return false;
                };
                self.outcome = Some(status.into());
            }
            _ => {}
        }
        true
    }
}

/// Process notifications without treating the absence of a message or usage
/// report as a successful or free Turn.
pub(super) async fn run(
    rpc: &mut Client,
    profile: ModelProfile,
    duration: Duration,
    review: Option<Review>,
    mcp: Option<InvestigationMcp>,
) -> io::Result<Value> {
    let (instructions, input, schema, mut bridge) = match (review, mcp) {
        (Some(review), None) => (review.instructions, review.input, Some(review.schema), None),
        (None, Some(server)) => {
            let (bridge, context) = InvestigationBridge::connect(server).await?;
            (
                INSTRUCTIONS.to_owned(),
                investigation_input(context)?,
                None,
                Some(bridge),
            )
        }
        _ => return Err(io::Error::other("tool grant does not match role")),
    };
    let analyst = bridge.is_some();
    let thread = start_thread(
        rpc,
        ThreadProfile::Isolated {
            model: &profile.model,
            instructions: &instructions,
            tools: bridge
                .as_ref()
                .map_or(&[], InvestigationBridge::declarations),
        },
    )
    .await
    .map_err(io::Error::other)?;
    let progress = Arc::new(Mutex::new(Progress::default()));
    let state = Arc::clone(&progress);
    let expected = thread.clone();
    rpc.on_notification(move |method, params| {
        state
            .lock()
            .is_ok_and(|mut p| p.update(&expected, analyst, method, params.unwrap_or(&Value::Null)))
    });
    let mut params =
        json!({"threadId":thread,"input":[{"type":"text","text":input}],"outputSchema":schema});
    if !profile.reasoning.is_empty() {
        params["effort"] = json!(profile.reasoning);
    }
    let mut deadline = Instant::now() + duration;
    let response = rpc
        .request("turn/start", &params)
        .await
        .map_err(io::Error::other)?;
    let id = response["turn"]["id"]
        .as_str()
        .ok_or_else(|| io::Error::other("no Turn id"))?;
    let mut cancelled = false;
    loop {
        {
            let mut p = progress
                .lock()
                .map_err(|_| io::Error::other("interrupted notification"))?;
            if p.turn.get_or_insert_with(|| id.into()) != id {
                return Err(io::Error::other("different Turn"));
            }
            if let Some(outcome) = &p.outcome {
                if !p.admitted.is_empty() && outcome == "completed" {
                    return Err(io::Error::other("unfinished tool call"));
                }
                let [input, cached, output] = p
                    .usage
                    .ok_or_else(|| io::Error::other("missing usage receipt"))?;
                let answer = p
                    .answer
                    .as_deref()
                    .and_then(|a| serde_json::from_str::<Value>(a).ok());
                return Ok(json!({
                    "status":if cancelled {"interrupted"} else {outcome.as_str()},
                    "answer":answer, "tools":p.tools, "proposal_recorded":p.proposal_recorded,
                    "usage":{"method":"codex_subscription","input_tokens":input,"cached_input_tokens":cached,"output_tokens":output}
                }));
            }
        }
        match timeout_at(deadline, rpc.next_event()).await {
            Ok(Ok(None)) => {}
            Ok(Ok(Some(call))) => {
                let bridge = bridge
                    .as_mut()
                    .filter(|_| !cancelled)
                    .ok_or_else(|| io::Error::other("no active investigation"))?;
                let result =
                    timeout_at(deadline, bridge.dispatch(&thread, id, &call.params)).await??;
                {
                    let (Some(call_id), Some(tool)) =
                        (call.params["callId"].as_str(), call.params["tool"].as_str())
                    else {
                        return Err(io::Error::other("missing admitted tool identity"));
                    };
                    let mut state = progress
                        .lock()
                        .map_err(|_| io::Error::other("interrupted notification"))?;
                    state.admitted.insert(call_id.to_owned(), tool.to_owned());
                    state.proposal_recorded |=
                        tool == "submit_hypothesis" && result["success"] == true;
                }
                call.reply(result).await.map_err(io::Error::other)?;
            }
            Ok(Err(e)) => return Err(io::Error::other(e)),
            Err(_) if !cancelled => {
                cancelled = true;
                rpc.request("turn/interrupt", &json!({"threadId":thread,"turnId":id}))
                    .await
                    .map_err(io::Error::other)?;
                deadline = Instant::now() + Duration::from_secs(5);
            }
            Err(_) => return Err(io::Error::other("unconfirmed cancellation")),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn model_input_keeps_requested_evidence_gaps_and_local_citations() {
        let initial = json!({
            "finding":{"id":"opaque","revision":"1"}, "through":"5",
            "question":"Why did this change?", "requirement":"Preserve the source.",
            "checked_at":"2026-12-23T01:00:00Z", "reads_left":10,
            "review":null, "comparisons":[], "comparisons_truncated":false,
            "initial_evidence":[
                {"kind":"source_message","passage":{"status":"unavailable"}},
                {"kind":"stored_memory","passage":{"status":"read","citation":1,"text":"Packed","later":true}},
            ],
            "revision_feedback":{"reason":"The normal task already fails."},
        });
        let text = investigation_input(initial.clone()).unwrap();
        let sent: Value = serde_json::from_str(&text).unwrap();
        assert_eq!(sent["initial_evidence"], initial["initial_evidence"]);
        assert_eq!(sent["revision_feedback"], initial["revision_feedback"]);
        assert_eq!(sent["checked_at"], initial["checked_at"]);
        for field in [
            "finding",
            "through",
            "comparisons",
            "review",
            "comparisons_truncated",
        ] {
            assert!(sent.get(field).is_none());
        }
    }

    #[test]
    fn trust_only_cumulative_usage_from_the_active_turn() {
        let mut progress = Progress::default();
        let usage = |turn: &str, input: u64| {
            json!({"threadId":"one","turnId":turn,
            "tokenUsage":{"total":{"inputTokens":input,"cachedInputTokens":19,"outputTokens":10}}})
        };
        let method = "thread/tokenUsage/updated";
        for count in [25, 25, 70] {
            assert!(progress.update("one", false, method, &usage("two", count)));
        }
        for invalid in [usage("two", 12), usage("two", 69), usage("other", 81)] {
            assert!(!progress.update("one", false, method, &invalid));
        }
        assert!(!progress.update("other", false, method, &usage("two", 100)));
        assert_eq!(progress.usage, Some([70, 19, 10]));
    }

    #[test]
    fn reviews_and_unrelated_tools_cannot_extend_the_authorized_investigation() {
        let mut progress = Progress::default();
        let event = |namespace: Option<&str>, tool: &str| {
            json!({"threadId":"one","turnId":"two",
            "item":{"type":"dynamicToolCall","id":"one","namespace":namespace,"tool":tool}})
        };
        let method = "item/completed";
        let valid = event(None, "submit_hypothesis");
        assert!(!progress.update("one", false, method, &valid));
        assert!(!progress.update(
            "one",
            true,
            method,
            &event(Some("other"), "submit_hypothesis")
        ));
        assert!(!progress.update("one", true, method, &event(None, "search")));
        assert!(!progress.update("one", true, method, &valid));
        progress
            .admitted
            .insert("one".into(), "submit_hypothesis".into());
        assert!(progress.update("one", true, method, &valid));
        assert!(!progress.update("one", true, method, &valid));
        assert_eq!(progress.tools, ["submit_hypothesis"]);
    }
}
