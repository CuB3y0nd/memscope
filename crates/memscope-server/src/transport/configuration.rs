//! Trusted local configuration for both observation sources.

use std::{env, fs, path::PathBuf};

use memscope_core::{BackendProfile, CaptureSource, CaptureSources, NativeWriteScope};
use serde::Deserialize;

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
}

/// Load the operator-provided source pair and its optional qualifications.
///
/// The shared file contains ingest grants. The Journal's read credential and
/// the verified native-write authority have separate configuration.
pub(super) fn capture_sources() -> Result<CaptureSources, Box<dyn std::error::Error>> {
    let path = env::var_os("MEMSCOPE_CAPTURE_CONFIG")
        .map_or_else(|| PathBuf::from("memscope-capture.json"), PathBuf::from);
    let bytes = fs::read(path)?;
    let capture: CaptureFile =
        serde_json::from_slice(&bytes).map_err(|_| "invalid capture configuration")?;
    Ok(CaptureSources {
        backend: capture.backend,
        execution: capture.execution,
        backend_profile: capture.backend_profile,
        native_write_scope: native_write_scope()?,
    })
}

/// Read the administrator's optional scope registration as one configuration pair.
fn native_write_scope() -> Result<Option<NativeWriteScope>, Box<dyn std::error::Error>> {
    match (
        env::var("MEMSCOPE_NATIVE_WRITE_SCOPE"),
        env::var("MEMSCOPE_NATIVE_WRITE_LIFECYCLE"),
    ) {
        (Ok(native_scope), Ok(scope_lifecycle)) => Ok(Some(NativeWriteScope { native_scope, scope_lifecycle })),
        (Err(env::VarError::NotPresent), Err(env::VarError::NotPresent)) => Ok(None),
        _ => Err("set both MEMSCOPE_NATIVE_WRITE_SCOPE and MEMSCOPE_NATIVE_WRITE_LIFECYCLE for an isolated write scope".into()),
    }
}
