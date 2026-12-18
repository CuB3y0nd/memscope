//! Source grants and field policy for the SDK startup exchange.

use serde::{Deserialize, Serialize};

use crate::observation::NativeRevisionScope;

/// Capture permissions for optional execution content.
#[derive(Clone, Copy, Default, Deserialize, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct ExecutionCapture {
    /// Permit task input and tool arguments.
    pub input: bool,
    /// Permit task and tool output.
    pub output: bool,
    /// Permit model request and response content and injected fragments.
    pub request: bool,
}

/// A write-only credential for one exact registered source.
#[derive(Serialize)]
pub struct SdkSource {
    /// Registered observation source identity.
    pub id: String,
    /// Bearer credential accepted for this source's observations.
    pub ingest_token: String,
}

/// The registered backend and the qualified adapter expected in the Target.
#[derive(Serialize)]
pub struct SdkBackend {
    /// Backend Adapter grant.
    pub source: SdkSource,
    /// Qualified adapter name.
    pub adapter: String,
    /// Exact qualified adapter version.
    pub version: String,
    /// Present only for an isolated deployment qualified to compare revisions.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub revision_scope: Option<NativeRevisionScope>,
}

/// The execution grant with the approved field policy.
#[derive(Serialize)]
pub struct SdkExecution {
    /// Execution Hook grant.
    pub source: SdkSource,
    /// Fields the application may submit.
    pub capture: ExecutionCapture,
}

/// Source grants that the SDK startup token is authorized to obtain.
#[derive(Serialize)]
pub struct SdkConnection {
    /// Backend grant if approved for this deployment.
    pub backend: Option<SdkBackend>,
    /// Execution grant if approved for this deployment.
    pub execution: Option<SdkExecution>,
}
