//! Read-only Journal tools over MCP Streamable HTTP.

use std::net::SocketAddr;
use std::sync::Arc;

use axum::Router;
use axum::extract::{Request, State};
use axum::http::{StatusCode, header, request::Parts};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use memscope_core::{Error, Journal};
use rmcp::handler::server::{router::tool::ToolRouter, wrapper::Parameters};
use rmcp::model::CallToolResult;
use rmcp::service::{RequestContext, RoleServer};
use rmcp::transport::streamable_http_server::{
    StreamableHttpServerConfig, StreamableHttpService, session::never::NeverSessionManager,
};
use rmcp::{ErrorData, ServerHandler, schemars, tool, tool_handler, tool_router};
use serde::Deserialize;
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

// MCP arguments address an immutable Journal version. Schemars includes the
// field documentation in the published tool schema.
#[derive(Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct InspectMemory {
    /// Immutable Journal version identifier.
    version_id: String,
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
        let token = context
            .extensions
            .get::<Parts>()
            .map(|parts| bearer(&parts.headers))
            .unwrap_or_default();
        let sources = match self.journal.registered_sources(token) {
            Ok(sources) => sources,
            Err(_) => {
                return Ok(CallToolResult::structured_error(
                    json!({"error": "unauthorized"}),
                ));
            }
        };
        serde_json::to_value(sources)
            .map(CallToolResult::structured)
            .map_err(|_| ErrorData::internal_error("journal_unavailable", None))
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
        let token = context
            .extensions
            .get::<Parts>()
            .map(|parts| bearer(&parts.headers))
            .unwrap_or_default();
        match self.journal.version(token, &args.version_id).await {
            Ok(version) => serde_json::to_value(version)
                .map(CallToolResult::structured)
                .map_err(|_| ErrorData::internal_error("journal_unavailable", None)),
            Err(Error::NotFound) => Ok(CallToolResult::structured_error(
                json!({"error": "not_found"}),
            )),
            Err(Error::Unauthorized) => Ok(CallToolResult::structured_error(
                json!({"error": "unauthorized"}),
            )),
            Err(_) => Err(ErrorData::internal_error("journal_unavailable", None)),
        }
    }
}

#[tool_handler(router = self.tool_router, name = "memscope")]
impl ServerHandler for JournalTools {}
