//! Deployment-qualified observation boundaries and their public description.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use crate::journal::AuthenticationAuthority;
use crate::{Error, Journal};

/// Evidence boundaries an adapter has qualified for its declared configuration.
#[derive(Clone, Copy, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BackendObservation {
    /// Input and response at the existing extraction call.
    Extract,
    /// Memory write confirmed by the native commit boundary.
    Write,
    /// Actual ordered retrieval result from the native call.
    Recall,
    /// A revision returned with a hit identifies the commit position of that
    /// record in a protected native lifetime, qualified separately from recall.
    RecallRevision,
    /// Single-record removal confirmed by the native commit boundary.
    Delete,
}

/// An approved adapter profile declared by the Target's deployment.
///
/// It describes supported evidence within this scope. Per-Run evidence can
/// still be missing and production modification requires separate authority.
#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BackendProfile {
    /// Adapter name, independent of runtime-instance identity.
    pub adapter: String,
    /// Qualified adapter or backend release.
    pub version: String,
    /// Credential-free settings that distinguish the qualified integration.
    pub configuration: BTreeMap<String, String>,
    /// Existing operation boundaries covered by the qualification.
    pub observations: Vec<BackendObservation>,
}

impl BackendProfile {
    /// Validate bounded metadata and unique registered observation kinds.
    pub(crate) fn valid(&self) -> bool {
        let valid_text = |value: &str| {
            (1..=128).contains(&value.len()) && value.bytes().all(|b| b.is_ascii_graphic())
        };
        valid_text(&self.adapter)
            && valid_text(&self.version)
            && self.configuration.len() <= 16
            && self
                .configuration
                .iter()
                .all(|(name, value)| valid_text(name) && valid_text(value))
            && !self.observations.is_empty()
            && (!self
                .observations
                .contains(&BackendObservation::RecallRevision)
                || (self.observations.contains(&BackendObservation::Write)
                    && self.observations.contains(&BackendObservation::Recall)))
            && self.observations.iter().collect::<BTreeSet<_>>().len() == self.observations.len()
    }
}

/// Credential-free registration information for the current deployment.
#[derive(Serialize)]
pub struct RegisteredSources {
    /// Source registered to report native memory observations.
    pub backend_source_id: String,
    /// Source registered to report task and execution observations.
    pub execution_source_id: String,
    /// A memory source grant has been verified by the Journal.
    pub backend_connection_confirmed: bool,
    /// An execution source grant has been verified by the Journal.
    pub execution_connection_confirmed: bool,
    /// Deployment's approved backend profile, if supplied.
    pub backend_profile: Option<BackendProfile>,
    /// Registered authority for authentication evidence at the task entry, when qualified.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub execution_authentication: Option<AuthenticationAuthority>,
}

/// Deployment grants visible to an authorized Workbench reader.
///
/// An enrolled check may be paused. The repair decision route still verifies
/// the operator session and the specific approved experiment on every request.
pub struct WorkbenchCapabilities {
    /// Capture registration and confirmed SDK connections.
    pub sources: RegisteredSources,
    /// At least one current public check has an online review grant.
    pub analyst_enrolled: bool,
    /// The local deployment accepts browser decisions on eligible repairs.
    pub repair_decisions: bool,
}

impl Journal {
    /// Report the registered source identities and deployment qualification.
    ///
    /// This describes the currently configured source, independently of the
    /// evidence a historical task made available. Connection confirmation
    /// records successful contact and does not establish ongoing liveness.
    ///
    /// # Errors
    /// Rejects unauthorized reads and reports storage errors separately.
    pub async fn workbench_capabilities(
        &self,
        token: &str,
    ) -> Result<WorkbenchCapabilities, Error> {
        self.authorize_read(token)?;
        let (backend_connection_confirmed, execution_connection_confirmed, analyst_enrolled) =
            sqlx::query_as::<_, (bool, bool, bool)>(
                "SELECT backend.connection_confirmed, execution.connection_confirmed,
                        EXISTS(SELECT FROM enabled_reviews)
                   FROM journal_sources backend CROSS JOIN journal_sources execution
                   WHERE backend.kind = 'backend' AND execution.kind = 'execution'",
            )
            .fetch_one(&self.pool)
            .await?;
        let sources = RegisteredSources {
            backend_source_id: self.sources.backend.id.clone(),
            execution_source_id: self.sources.execution.id.clone(),
            backend_connection_confirmed,
            execution_connection_confirmed,
            backend_profile: self.sources.backend_profile.clone(),
            execution_authentication: self.sources.execution_authentication.clone(),
        };
        Ok(WorkbenchCapabilities {
            sources,
            analyst_enrolled,
            repair_decisions: self.allow_repair_decisions,
        })
    }
}
