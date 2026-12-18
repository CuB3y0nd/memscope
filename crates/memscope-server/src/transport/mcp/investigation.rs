//! Private MCP tools for one prepared Finding, independent of the public router.

use std::sync::Arc;
use std::time::Duration;

use memscope_core::analyst::Investigation;
use memscope_protocol::investigation::ReadInvestigationEvidence;
use rmcp::handler::server::{router::tool::ToolRouter, wrapper::Parameters};
use rmcp::model::CallToolResult;
use rmcp::transport::async_rw::AsyncRwTransport;
use rmcp::{ErrorData, ServerHandler, ServiceExt, tool, tool_handler, tool_router};
use tokio::io::{AsyncRead, AsyncWrite};
use tokio::sync::Mutex;

use super::read_result;

/// Serve a trusted local launcher's stream with the prepared evidence grant.
/// The peer cannot supply a Finding ID, search query, or destination.
pub(crate) async fn serve_investigation(
    investigation: Investigation,
    input: impl AsyncRead + Send + Unpin + 'static,
    output: impl AsyncWrite + Send + Unpin + 'static,
) -> Result<(), Box<dyn std::error::Error>> {
    let tools = InvestigationTools {
        scope: Arc::new(Mutex::new(investigation)),
        tool_router: Arc::new(InvestigationTools::tool_router()),
    };
    let transport = AsyncRwTransport::new(input, output).with_max_line_length(16 * 1024);
    tokio::time::timeout(Duration::from_secs(180), async move {
        tools.serve(transport).await?.waiting().await?;
        Ok(())
    })
    .await?
}

/// Tools with only the authority carried by the trusted launch operation.
#[derive(Clone)]
struct InvestigationTools {
    scope: Arc<Mutex<Investigation>>,
    tool_router: Arc<ToolRouter<Self>>,
}

#[tool_router]
impl InvestigationTools {
    /// Read only the question and the operator's selected starting context.
    #[tool(
        description = "Read the investigation question and explicitly selected starting evidence for the prepared Finding.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn investigation_context(&self) -> Result<CallToolResult, ErrorData> {
        read_result(self.scope.lock().await.initial().await)
    }

    /// Resolve one exact evidence relationship within the prepared investigation.
    #[tool(
        description = "Resolve a specific missing field for the current Finding. State the question that needs the evidence. Reads one verified relation and returns a bounded excerpt or an explicit gap.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn read_linked_evidence(
        &self,
        Parameters(request): Parameters<ReadInvestigationEvidence>,
    ) -> Result<CallToolResult, ErrorData> {
        read_result(self.scope.lock().await.read(request).await)
    }
}

#[tool_handler(router = self.tool_router, name = "memscope-investigation")]
impl ServerHandler for InvestigationTools {}
