//! Read-only Journal tools over MCP Streamable HTTP.

mod investigation;

pub use investigation::InvestigationMcp;

use std::net::SocketAddr;
use std::sync::Arc;

use axum::Router;
use axum::extract::{Request, State};
use axum::http::{StatusCode, header, request::Parts};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use memscope_core::{Error, Journal};
use memscope_protocol::evidence::MemorySearch;
use memscope_protocol::finding::FindingRef;
use memscope_protocol::inspection::{InspectEvidence, ListMemoryUses};
use rmcp::handler::server::{router::tool::ToolRouter, wrapper::Parameters};
use rmcp::model::CallToolResult;
use rmcp::service::{RequestContext, RoleServer};
use rmcp::transport::streamable_http_server::session::never::NeverSessionManager;
use rmcp::transport::streamable_http_server::{StreamableHttpServerConfig, StreamableHttpService};
use rmcp::{ErrorData, ServerHandler, tool, tool_handler, tool_router};
use serde::Serialize;
use serde_json::json;

use super::bearer;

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

/// Forward the MCP middleware's credential so Core also authorizes each query.
fn read_token(context: &RequestContext<RoleServer>) -> &str {
    context
        .extensions
        .get::<Parts>()
        .map(|parts| bearer(&parts.headers))
        .unwrap_or_default()
}

/// Encode tool results while keeping internal Journal failures out of tool output.
fn tool_result(result: Result<impl Serialize, Error>) -> Result<CallToolResult, ErrorData> {
    match result {
        Ok(value) => serde_json::to_value(value)
            .map(|value| {
                let mut result = CallToolResult::success(Vec::new());
                result.structured_content = Some(value);
                result
            })
            .map_err(|_| ErrorData::internal_error("journal_unavailable", None)),
        Err(Error::NotFound) => Ok(CallToolResult::structured_error(
            json!({"error": "not_found"}),
        )),
        Err(Error::Unauthorized) => Ok(CallToolResult::structured_error(
            json!({"error": "unauthorized"}),
        )),
        Err(Error::Conflict) => Ok(CallToolResult::structured_error(
            json!({"error":"conflict"}),
        )),
        Err(Error::InvalidEvidenceRequest) => Ok(CallToolResult::structured_error(
            json!({"error": "invalid_evidence_request"}),
        )),
        Err(Error::ContentBudgetExceeded) => Ok(CallToolResult::structured_error(
            json!({"error": "content_budget_exceeded"}),
        )),
        Err(Error::InvalidSearchQuery) => Ok(CallToolResult::structured_error(
            json!({"error": "invalid_search_query"}),
        )),
        Err(Error::InvalidPageSize) => Ok(CallToolResult::structured_error(
            json!({"error": "invalid_page_size"}),
        )),
        Err(Error::InvalidPageQuery) => Ok(CallToolResult::structured_error(
            json!({"error": "invalid_page_query"}),
        )),
        Err(Error::InvalidCursor) => Ok(CallToolResult::structured_error(
            json!({"error": "invalid_cursor"}),
        )),
        Err(Error::SearchTimedOut) => Ok(CallToolResult::structured_error(
            json!({"error": "search_timeout"}),
        )),
        Err(_) => Err(ErrorData::internal_error("journal_unavailable", None)),
    }
}

#[tool_router]
impl JournalTools {
    /// Read the same public Finding revision as HTTP under the current read grant.
    #[tool(
        description = "Read an exact public Finding revision and its supporting check reference.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn get_finding(
        &self,
        Parameters(reference): Parameters<FindingRef>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        tool_result(
            self.journal
                .finding(read_token(&context), &reference.id, &reference.revision)
                .await,
        )
    }

    /// Search the same observed versions as HTTP through the authorized Core query.
    #[tool(
        description = "Find exact Journal references by case-insensitive literal text without returning their bodies.",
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
        tool_result(
            self.journal
                .search_evidence(read_token(&context), &args.query)
                .await,
        )
    }

    /// Page the same verified uses of an exact observed version as HTTP.
    #[tool(
        description = "Page verified model-request uses of an exact observed memory version at a fixed Journal boundary.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn list_memory_uses(
        &self,
        Parameters(args): Parameters<ListMemoryUses>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        tool_result(
            self.journal
                .list_memory_uses(
                    read_token(&context),
                    &args.reference,
                    args.limit,
                    args.after.as_deref(),
                )
                .await,
        )
    }

    /// Inspect scoped metadata or a specifically selected content field.
    #[tool(
        description = "Inspect an exact Journal reference. Returns metadata unless a supported content selection and byte budget are supplied.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn inspect_evidence(
        &self,
        Parameters(args): Parameters<InspectEvidence>,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, ErrorData> {
        tool_result(
            self.journal
                .inspect_evidence(read_token(&context), args)
                .await,
        )
    }
}

#[tool_handler(router = self.tool_router, name = "memscope")]
impl ServerHandler for JournalTools {}
