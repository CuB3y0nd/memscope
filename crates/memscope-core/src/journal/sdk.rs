//! Resolve a deployment's SDK token to existing source grants.

use memscope_protocol::sdk::{SdkBackend, SdkConnection, SdkExecution, SdkSource};
use serde::Deserialize;

use super::sources::{CaptureSource, authorize};
use crate::{Error, Journal};

/// The exact source set approved for an SDK token.
#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Sources {
    Backend,
    Execution,
    Both,
}

/// Deployment-owned limits for a single SDK connection credential.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SdkRegistration {
    /// Credential accepted only by the SDK connection operation.
    pub(super) token: String,
    sources: Sources,
}

impl SdkRegistration {
    /// Whether this SDK can obtain the registered Backend Adapter credential.
    pub(super) fn backend(&self) -> bool {
        matches!(self.sources, Sources::Backend | Sources::Both)
    }

    fn execution(&self) -> bool {
        matches!(self.sources, Sources::Execution | Sources::Both)
    }
}

impl Journal {
    /// Resolve only the registered source grants allowed by the SDK token.
    ///
    /// Confirm contact for those sources without writing observations. The
    /// returned grants are write-only and must stay within the SDK process.
    ///
    /// # Errors
    /// Rejects other credentials and returns storage or registration failures.
    pub async fn connect_sdk(&self, token: &str) -> Result<SdkConnection, Error> {
        let registration = self.sources.sdk.as_ref().ok_or(Error::Unauthorized)?;
        authorize(token, &registration.token)?;
        let backend = if registration.backend() {
            let profile = self
                .sources
                .backend_profile
                .as_ref()
                .ok_or(Error::InvalidSource)?;
            Some(SdkBackend {
                source: source_grant(&self.sources.backend),
                adapter: profile.adapter.clone(),
                version: profile.version.clone(),
                revision_scope: self.sources.recall_scope().cloned(),
            })
        } else {
            None
        };
        let execution = registration.execution().then(|| SdkExecution {
            source: source_grant(&self.sources.execution),
            capture: self.sources.execution_capture,
        });
        sqlx::query(
            "UPDATE journal_sources SET connection_confirmed = true
             WHERE NOT connection_confirmed
               AND (($1 AND kind = 'backend') OR ($2 AND kind = 'execution'))",
        )
        .bind(backend.is_some())
        .bind(execution.is_some())
        .execute(&self.pool)
        .await?;
        Ok(SdkConnection { backend, execution })
    }
}

fn source_grant(source: &CaptureSource) -> SdkSource {
    SdkSource {
        id: source.id.clone(),
        ingest_token: source.ingest_token.clone(),
    }
}
