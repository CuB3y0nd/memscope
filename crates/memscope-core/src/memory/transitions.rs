//! Validation of native evidence for direct version transitions.

use memscope_protocol::NativeWrite;
use serde::{Deserialize, Serialize};

use crate::Error;
use crate::evidence::MAX_CAPTURED_CONTENT_BYTES;

/// Approved scope of a qualified single-writer integration.
///
/// Register it only for a dedicated Journal whose deployment enforces one
/// writer and whose native commit positions have been qualified.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NativeWriteScope {
    /// Backend-defined scope of the isolated writer.
    pub native_scope: String,
    /// UUID for this incarnation of the isolated scope.
    pub scope_lifecycle: String,
}

impl NativeWriteScope {
    /// Allocate a fresh lifecycle for a previously qualified isolated scope.
    ///
    /// Persist this registration and reuse it across Journal restarts while
    /// the native scope remains the same. Preparing it grants no authority
    /// until the Journal opens with the registration.
    ///
    /// # Errors
    /// Rejects a scope whose identifier cannot be used in native evidence.
    pub fn prepare(native_scope: String) -> Result<Self, Error> {
        let registration = Self {
            native_scope,
            scope_lifecycle: uuid::Builder::from_random_bytes(rand::random())
                .into_uuid()
                .to_string(),
        };
        if !registration.valid() {
            return Err(Error::InvalidSource);
        }
        Ok(registration)
    }

    /// Check format and length before the registration is persisted.
    pub(crate) fn valid(&self) -> bool {
        (1..=128).contains(&self.native_scope.len())
            && !self.native_scope.contains('\0')
            && canonical_uuid(&self.scope_lifecycle)
    }

    /// Match the capture to the exact registered scope incarnation.
    pub(crate) fn covers(&self, evidence: &NativeWrite) -> bool {
        self.native_scope == evidence.native_scope
            && self.scope_lifecycle == evidence.scope_lifecycle
    }
}

/// Validate a native position and any exact predecessor claim.
pub(crate) fn valid_write(
    evidence: &NativeWrite,
    event_id: &str,
    operation_id: Option<&str>,
) -> bool {
    let Some(position) = native_position(&evidence.position) else {
        return false;
    };
    operation_id.is_some()
        && evidence.previous.as_ref().is_none_or(|previous| {
            previous.event_id != event_id
                && canonical_uuid(&previous.event_id)
                && native_position(&previous.position).is_some_and(|earlier| earlier < position)
                && (1..=MAX_CAPTURED_CONTENT_BYTES).contains(&previous.text.len())
                && !previous.text.contains('\0')
        })
}

fn canonical_uuid(value: &str) -> bool {
    uuid::Uuid::parse_str(value).is_ok_and(|id| id.to_string() == value)
}

fn native_position(value: &str) -> Option<u64> {
    let position = value.parse::<u64>().ok()?;
    (position.to_string() == value).then_some(position)
}
