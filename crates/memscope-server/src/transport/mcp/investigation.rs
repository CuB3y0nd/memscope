//! Private MCP tools for one prepared Finding, independent of the public router.

use std::sync::Arc;
use std::time::Duration;

use memscope_core::analyst::Investigation;
use memscope_protocol::investigation::evidence::{
    ReadLinkedEvidence, ReadPublishedResult, StartInvestigation,
};
use memscope_protocol::investigation::proposal::SubmitHypothesis;
use rmcp::handler::server::{router::tool::ToolRouter, wrapper::Parameters};
use rmcp::model::CallToolResult;
use rmcp::transport::async_rw::AsyncRwTransport;
use rmcp::{ErrorData, ServerHandler, ServiceExt, tool, tool_handler, tool_router};
use tokio::io::{AsyncRead, AsyncWrite};
use tokio::sync::Mutex;

use super::tool_result;

/// A single MCP peer owns the evidence ledger for one prepared investigation.
pub struct InvestigationMcp {
    tools: InvestigationTools,
    deadline: tokio::time::Instant,
}

impl InvestigationMcp {
    /// Start one allowance for the whole investigation, independent of transport.
    pub(crate) fn new(investigation: Investigation) -> Self {
        Self {
            tools: InvestigationTools {
                scope: Arc::new(Mutex::new(investigation)),
                tool_router: Arc::new(InvestigationTools::tool_router()),
            },
            deadline: tokio::time::Instant::now() + Duration::from_secs(180),
        }
    }

    /// Serve one already admitted private stream. Clients cannot change
    /// subjects or destinations. The deadline starts when the grant is opened.
    ///
    /// # Errors
    /// Returns an I/O error on a failed handshake, transport loss or timeout.
    pub async fn serve(
        self,
        input: impl AsyncRead + Send + Unpin + 'static,
        output: impl AsyncWrite + Send + Unpin + 'static,
    ) -> std::io::Result<()> {
        let transport = AsyncRwTransport::new(input, output).with_max_line_length(16 * 1024);
        tokio::time::timeout_at(self.deadline, async move {
            let peer = self
                .tools
                .serve(transport)
                .await
                .map_err(std::io::Error::other)?;
            peer.waiting().await.map_err(std::io::Error::other)?;
            Ok(())
        })
        .await?
    }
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
        description = "Get the question, starting evidence and read allowance once.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn investigation_context(
        &self,
        Parameters(_): Parameters<StartInvestigation>,
    ) -> Result<CallToolResult, ErrorData> {
        tool_result(self.scope.lock().await.initial().await)
    }

    /// Resolve one exact evidence relationship within the prepared investigation.
    #[tool(
        description = "Read one verified evidence field for a named gap. For a failed repair's companion, pass a listed repair_slot. Repeats return citations.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn read_linked_evidence(
        &self,
        Parameters(request): Parameters<ReadLinkedEvidence>,
    ) -> Result<CallToolResult, ErrorData> {
        tool_result(self.scope.lock().await.read(request).await)
    }

    /// Published evidence cannot be used to reach either underlying arm Journal.
    #[tool(
        description = "Read the review or one published comparison field.",
        annotations(
            read_only_hint = true,
            destructive_hint = false,
            open_world_hint = false
        )
    )]
    async fn read_published_result(
        &self,
        Parameters(request): Parameters<ReadPublishedResult>,
    ) -> Result<CallToolResult, ErrorData> {
        tool_result(self.scope.lock().await.published(request).await)
    }

    /// Record a proposed change and its paired validation tasks.
    #[tool(
        description = "Propose an affected task that distinguishes the flagged memory from its source. Make the normal task ask for one fact with a short answer. Its subject and the retained fact must appear in both texts. Cite the complete source and memory. For multiple concerns, key each literal edit to the concerns it addresses.",
        annotations(
            read_only_hint = false,
            destructive_hint = false,
            idempotent_hint = true,
            open_world_hint = false
        )
    )]
    async fn submit_hypothesis(
        &self,
        Parameters(request): Parameters<SubmitHypothesis>,
    ) -> Result<CallToolResult, ErrorData> {
        tool_result(self.scope.lock().await.submit(request).await)
    }
}

#[tool_handler(router = self.tool_router, name = "memscope-investigation")]
impl ServerHandler for InvestigationTools {}
