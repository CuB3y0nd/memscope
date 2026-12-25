//! Translate isolated App Server tool requests to a single admitted MCP peer.
//! Tool schemas, permission checks and receipts come from that peer. The
//! guest never receives a Journal address, credentials or a subject selector.

use std::collections::BTreeSet;
use std::io;

use super::InvestigationMcp;
use rmcp::model::CallToolRequestParams;
use rmcp::service::RunningService;
use rmcp::{RoleClient, ServiceExt};
use serde_json::{Value, json};

/// The host resolves this MCP call before mounting the model's tools.
const INITIAL_CONTEXT: &str = "investigation_context";

/// The model can only request follow-up evidence or submit a proposal.
const TOOLS: [&str; 3] = [
    "read_linked_evidence",
    "read_published_result",
    "submit_hypothesis",
];

/// Each Turn owns a fresh transport and shares its one evidence allowance
/// across all calls. An independent Reviewer never gets a bridge.
pub struct InvestigationBridge {
    peer: RunningService<RoleClient, ()>,
    calls: BTreeSet<String>,
    declarations: Vec<Value>,
}

impl InvestigationBridge {
    /// Discover the actual server surface and read the approved starting
    /// context into the same citation ledger before any model call.
    ///
    /// # Errors
    /// Rejects a failed handshake, unexpected catalog or unavailable context.
    pub async fn connect(server: InvestigationMcp) -> io::Result<(Self, Value)> {
        let (host, transport) = tokio::io::duplex(16 * 1024);
        let (input, output) = tokio::io::split(host);
        tokio::spawn(server.serve(input, output));
        let peer = ().serve(transport).await.map_err(io::Error::other)?;
        let tools = peer.list_all_tools().await.map_err(io::Error::other)?;
        if tools.len() != TOOLS.len() + 1
            || !TOOLS
                .into_iter()
                .chain(std::iter::once(INITIAL_CONTEXT))
                .all(|name| tools.iter().any(|t| t.name == name))
        {
            return Err(io::Error::other("unexpected investigation tool set"));
        }
        let initial = peer
            .call_tool(
                CallToolRequestParams::new(INITIAL_CONTEXT).with_arguments(Default::default()),
            )
            .await
            .map_err(io::Error::other)?;
        let context = initial
            .structured_content
            .filter(|_| initial.is_error != Some(true))
            .ok_or_else(|| io::Error::other("investigation context unavailable"))?;
        let declarations = tools
            .into_iter()
            .filter(|tool| tool.name != INITIAL_CONTEXT)
            .map(|tool| {
                json!({
                    "type":"function", "name":tool.name, "description":tool.description,
                    "inputSchema":tool.input_schema,
                })
            })
            .collect();
        Ok((
            Self {
                peer,
                calls: BTreeSet::new(),
                declarations,
            },
            context,
        ))
    }

    /// Return the negotiated schemas without duplicating the MCP definitions.
    pub fn declarations(&self) -> &[Value] {
        &self.declarations
    }

    /// Check provenance before touching the Journal. Return exactly one copy
    /// of the structured MCP response, never diagnostics from the transport.
    ///
    /// # Errors
    /// Rejects cross-Turn calls, replays, malformed envelopes and transport failure.
    pub async fn dispatch(
        &mut self,
        thread: &str,
        turn: &str,
        params: &Value,
    ) -> io::Result<Value> {
        let (Some(tool), Some(arguments), Some(id)) = (
            params["tool"].as_str(),
            params["arguments"].as_object(),
            params["callId"].as_str(),
        ) else {
            return Err(io::Error::other("malformed tool request"));
        };
        if params["threadId"] != thread
            || params["turnId"] != turn
            || !params["namespace"].is_null()
            || !TOOLS.contains(&tool)
            || id.is_empty()
            || self.calls.len() >= 32
            || !self.calls.insert(id.to_owned())
        {
            return Err(io::Error::other("unadmitted tool request"));
        }
        let request = CallToolRequestParams::new(tool.to_owned()).with_arguments(arguments.clone());
        let (success, data) = match self.peer.call_tool(request).await {
            Ok(result) if result.is_error == Some(true) && result.structured_content.is_none() => {
                (false, json!({"error":"invalid_arguments"}))
            }
            Ok(result) => (
                result.is_error != Some(true),
                result
                    .structured_content
                    .ok_or_else(|| io::Error::other("MCP omitted structured evidence"))?,
            ),
            Err(rmcp::ServiceError::McpError(error))
                if error.code == rmcp::model::ErrorCode::INVALID_PARAMS =>
            {
                (false, json!({"error":"invalid_arguments"}))
            }
            Err(_) => return Err(io::Error::other("investigation peer unavailable")),
        };
        Ok(
            json!({"success":success, "contentItems":[{"type":"inputText","text":data.to_string()}]}),
        )
    }
}
