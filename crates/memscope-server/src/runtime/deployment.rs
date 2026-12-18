//! Load the server's capture configuration and isolated writer registration.

use std::fs;
use std::path::Path;

use memscope_core::journal::SdkRegistration;
use memscope_core::journal::{AuthenticationAuthority, BackendProfile};
use memscope_core::journal::{CaptureSource, CaptureSources};
use memscope_protocol::observation::NativeRevisionScope;
use memscope_protocol::sdk::ExecutionCapture;
use serde::Deserialize;

/// Capture registration kept by the Journal deployment.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct CaptureFile {
    /// Startup credential and approved source scope.
    sdk: Option<SdkRegistration>,
    /// Content the execution source may report independently of enrollment.
    #[serde(default)]
    execution_capture: ExecutionCapture,
    /// Backend Adapter identity and credential.
    backend: CaptureSource,
    /// Execution Hook identity and credential.
    execution: CaptureSource,
    /// Verified adapter profile supplied by the deployment, when available.
    backend_profile: Option<BackendProfile>,
    /// Deployment-approved identity issuer and method for the Execution Hook.
    execution_authentication: Option<AuthenticationAuthority>,
    /// Deployment-qualified capture boundary for all memory insertions.
    #[serde(default)]
    complete_context_mapping: bool,
}

/// Load the deployment's source grants and optional Journal-only registration.
///
/// The shared file contains ingest grants. The Journal's read credential and
/// the verified native-write authority have separate configuration.
///
/// # Errors
/// Reports unreadable or invalid configuration before the Journal opens.
pub(super) fn capture_sources(
    capture_path: &Path,
    registration_path: Option<&Path>,
) -> Result<CaptureSources, Box<dyn std::error::Error>> {
    let bytes = fs::read(capture_path)?;
    let capture: CaptureFile =
        serde_json::from_slice(&bytes).map_err(|_| "invalid capture configuration")?;
    let native_write_scope = registration_path
        .map(
            |path| -> Result<NativeRevisionScope, Box<dyn std::error::Error>> {
                let bytes = fs::read(path)?;
                serde_json::from_slice(&bytes)
                    .map_err(|_| "invalid native write registration".into())
            },
        )
        .transpose()?;
    Ok(CaptureSources {
        sdk: capture.sdk,
        execution_capture: capture.execution_capture,
        backend: capture.backend,
        execution: capture.execution,
        backend_profile: capture.backend_profile,
        native_write_scope,
        execution_authentication: capture.execution_authentication,
        complete_context_mapping: capture.complete_context_mapping,
    })
}
