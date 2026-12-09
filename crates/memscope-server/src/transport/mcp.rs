//! Read-only Journal tools over MCP Streamable HTTP.

use std::net::SocketAddr;
use std::sync::Arc;

use axum::Router;
use axum::extract::{Request, State};
use axum::http::{StatusCode, header, request::Parts};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use memscope_core::{Error, Journal};
use memscope_protocol::MemorySearch;
use rmcp::handler::server::{router::tool::ToolRouter, wrapper::Parameters};
use rmcp::model::{CallToolResult, ContentBlock};
use rmcp::service::{RequestContext, RoleServer};
use rmcp::transport::streamable_http_server::{
    StreamableHttpServerConfig, StreamableHttpService, session::never::NeverSessionManager,
};
use rmcp::{ErrorData, ServerHandler, schemars, tool, tool_handler, tool_router};
use serde::{Deserialize, Serialize};
use serde_json::json;

use super::{bearer, trace_presentation};

/// Mount stateless read tools with loopback host and origin checks.
///
/// The MCP router uses the listener's address to restrict the hosts and origins
/// accepted by the streamable HTTP transport. Its middleware checks the Journal
/// read credential before passing requests to the tool service.
pub(super) fn router(journal: Journal, address: SocketAddr) -> Router {
    let journal = Arc::new(journal);
    let tools = JournalTools {
        journal: Arc::clone(&journal),
        tool_router: Arc::new(JournalTools::tool_router()),
    };
    let config = StreamableHttpServerConfig::default()
        .with_legacy_session_mode(false)
        .with_json_response(true)
        .with_allowed_hosts([address.to_string(), format!("localhost:{}", address.port())])
        .with_allowed_origins([
            format!("http://{address}"),
            format!("http://localhost:{}", address.port()),
        ])
        .with_max_request_body_bytes(16 * 1024);
    let service = StreamableHttpService::new(
        move || Ok(tools.clone()),
        Arc::new(NeverSessionManager::default()),
        config,
    );
    Router::new()
        .route_service("/mcp", service)
        .route_layer(middleware::from_fn_with_state(journal, require_read))
}

/// Require a Journal read credential for discovery and tool calls.
///
/// Mark the authorization header as sensitive before forwarding the request.
/// Respond with `401` and a Bearer challenge when Core rejects the credential.
async fn require_read(
    State(journal): State<Arc<Journal>>,
    mut request: Request,
    next: Next,
) -> Response {
    if let Some(value) = request.headers_mut().get_mut(header::AUTHORIZATION) {
        value.set_sensitive(true);
    }
    if journal.authorize_read(bearer(request.headers())).is_err() {
        return (
            StatusCode::UNAUTHORIZED,
            [(header::WWW_AUTHENTICATE, "Bearer")],
        )
            .into_response();
    }
    next.run(request).await
}

/// Read tools backed by the same authorized Core queries as the HTTP API.
#[derive(Clone)]
struct JournalTools {
    /// Journal consulted for version content and read authorization.
    journal: Arc<Journal>,
    /// Registry of the read-only tools exposed on this endpoint.
    tool_router: Arc<ToolRouter<Self>>,
}

// MCP arguments address an immutable Journal version. Schemars includes the
// field documentation in the published tool schema.
#[derive(Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct InspectMemory {
    /// Immutable Journal version identifier.
    version_id: String,
}

/// Address a chunk by its parent event and evidence slot.
#[derive(Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct ReadContent {
    /// Registered source that reported the event.
    source_id: String,
    /// Immutable event whose field owns the content.
    event_id: String,
    /// Field name from the event's content summaries.
    field: String,
    /// Zero-based index of the stored chunk.
    index: u32,
}

/// A task reference scoped to the Execution Hook source that recorded it.
#[derive(Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct InspectRun {
    /// Registered Execution Hook source identifier.
    source_id: String,
    /// Run identifier within that source.
    run_id: String,
}

/// A recorded model context event scoped to its Execution Hook source.
#[derive(Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct TraceMemorySources {
    /// Registered Execution Hook source identifier.
    source_id: String,
    /// The context event identifier returned by inspect_run.
    event_id: String,
}

/// Forward the MCP middleware's credential so Core also authorizes each query.
fn read_token(context: &RequestContext<RoleServer>) -> &str {
    context
        .extensions
        .get::<Parts>()
        .map(|parts| bearer(&parts.headers))
        .unwrap_or_default()
}

/// Encode read results while keeping internal Journal failures out of tool output.
fn read_result(result: Result<impl Serialize, Error>) -> Result<CallToolResult, ErrorData> {
    match result {
        Ok(value) => serde_json::to_value(value)
            .map(CallToolResult::structured)
            .map_err(|_| ErrorData::internal_error("journal_unavailable", None)),
        Err(Error::NotFound) => Ok(CallToolResult::structured_error(
            json!({"error": "not_found"}),
        )),
        Err(Error::Unauthorized) => Ok(CallToolResult::structured_error(
            json!({"error": "unauthorized"}),
        )),
        Err(Error::InvalidSearchQuery) => Ok(CallToolResult::structured_error(
            json!({"error": "invalid_search_query"}),
        )),
        Err(Error::SearchTimedOut) => Ok(CallToolResult::structured_error(
            json!({"error": "search_timeout"}),
        )),
        Err(_) => Err(ErrorData::internal_error("journal_unavailable", None)),
    }
}

#[tool_router]
impl JournalTools {
    /// Read deployment source registrations under the Journal read grant.
    #[tool(
        description = "Read the current source identities and qualified observation boundaries.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    fn list_sources(
        &self,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        read_result(self.journal.registered_sources(read_token(&context)))
    }

    /// Search the same observed versions as HTTP through the authorized Core query.
    #[tool(
        description = "Search observed memory text in the Journal with a case-insensitive literal substring.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn search_memories(
        &self,
        Parameters(args): Parameters<MemorySearch>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        read_result(
            self.journal
                .search_versions(read_token(&context), &args.query)
                .await,
        )
    }

    /// Find likely text matches through the same authorized query as the Workbench.
    #[tool(
        description = "Find similar observed memory text by word spelling. Results rank retained versions by text similarity.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn find_similar_memories(
        &self,
        Parameters(args): Parameters<MemorySearch>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        read_result(
            self.journal
                .find_similar_versions(read_token(&context), &args.query)
                .await,
        )
    }

    /// Resolve the same immutable version as HTTP, forwarding the read credential to Core.
    ///
    /// Return structured Journal data on success and a tool error for a missing
    /// version or rejected credential. Other failures return a generic MCP
    /// internal error.
    #[tool(
        description = "Read an exact observed memory version and its capture event from the Journal.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn inspect_memory(
        &self,
        Parameters(args): Parameters<InspectMemory>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        read_result(
            self.journal
                .version(read_token(&context), &args.version_id)
                .await,
        )
    }

    /// Return a bounded chunk belonging to an authorized parent event field.
    #[tool(
        description = "Read one ordered evidence chunk from a recorded event field.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn read_content(
        &self,
        Parameters(args): Parameters<ReadContent>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        let field = serde_json::from_value(json!(args.field))
            .map_err(|_| ErrorData::invalid_params("unknown content field", None))?;
        read_result(
            self.journal
                .content_chunk(
                    read_token(&context),
                    &args.source_id,
                    &args.event_id,
                    field,
                    args.index,
                )
                .await,
        )
    }

    /// Return the same recorded task evidence as HTTP for an authorized Run.
    /// Core resolves the source and task together and retains missing evidence.
    #[tool(
        description = "Read a recorded task's start, ordered recalls, model context, and outcome.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn inspect_run(
        &self,
        Parameters(args): Parameters<InspectRun>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        read_result(
            self.journal
                .run(read_token(&context), &args.source_id, &args.run_id)
                .await,
        )
    }

    /// Follow verified links for a recorded model context through Core.
    ///
    /// Missing evidence ends the trace at the last verified observation.
    #[tool(
        description = "Trace a recorded model context to its verified recall result, historical memory, write, and extraction.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn trace_memory_sources(
        &self,
        Parameters(args): Parameters<TraceMemorySources>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        let trace = self
            .journal
            .trace_memory_sources(read_token(&context), &args.source_id, &args.event_id)
            .await;
        let relationships = trace.as_ref().ok().map(trace_presentation::relationships);
        let mut result = read_result(trace)?;
        if let Some(relationships) = relationships {
            result.content.push(ContentBlock::text(relationships));
        }
        Ok(result)
    }
}

#[tool_handler(router = self.tool_router, name = "memscope")]
impl ServerHandler for JournalTools {}
