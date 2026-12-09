//! Load source configuration and prepare isolated native write registrations.

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;

use memscope_core::{
    AuthenticationAuthority, BackendProfile, CaptureSource, CaptureSources, NativeWriteScope,
};
use serde::Deserialize;

#[cfg(unix)]
use std::os::unix::fs::OpenOptionsExt;

/// Connection file distributed by the deployment to the Journal and SDK.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct CaptureFile {
    /// Origin used by the producer's background delivery workers.
    #[serde(rename = "journal_url")]
    _journal_url: String,
    /// Backend Adapter identity and credential.
    backend: CaptureSource,
    /// Execution Hook identity and credential.
    execution: CaptureSource,
    /// Verified adapter profile supplied by the deployment, when available.
    backend_profile: Option<BackendProfile>,
    /// Deployment-approved identity issuer and method for the Execution Hook.
    execution_authentication: Option<AuthenticationAuthority>,
}

/// Load the deployment's source grants and optional Journal-only registration.
///
/// The shared file contains ingest grants. The Journal's read credential and
/// the verified native-write authority have separate configuration.
///
/// # Errors
/// Reports unreadable or invalid configuration before the Journal opens.
pub(crate) fn capture_sources(
    capture_path: &Path,
    registration_path: Option<&Path>,
) -> Result<CaptureSources, Box<dyn std::error::Error>> {
    let bytes = fs::read(capture_path)?;
    let capture: CaptureFile =
        serde_json::from_slice(&bytes).map_err(|_| "invalid capture configuration")?;
    let native_write_scope = registration_path
        .map(
            |path| -> Result<NativeWriteScope, Box<dyn std::error::Error>> {
                let bytes = fs::read(path)?;
                serde_json::from_slice(&bytes)
                    .map_err(|_| "invalid native write registration".into())
            },
        )
        .transpose()?;
    Ok(CaptureSources {
        backend: capture.backend,
        execution: capture.execution,
        backend_profile: capture.backend_profile,
        native_write_scope,
        execution_authentication: capture.execution_authentication,
    })
}

/// Create a private registration for a qualified isolated writer.
///
/// # Errors
/// Rejects invalid scope identifiers, existing files, and file write failures.
pub(crate) fn prepare_native_write_scope(
    native_scope: String,
    output: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let registration = NativeWriteScope::prepare(native_scope)?;
    let mut bytes = serde_json::to_vec_pretty(&registration)?;
    bytes.push(b'\n');
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    options.mode(0o600);
    options.open(output)?.write_all(&bytes)?;
    Ok(())
}
