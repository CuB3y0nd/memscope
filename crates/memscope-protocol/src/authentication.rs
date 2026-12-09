//! Identity evidence captured at a Target's authenticated task entry.

use serde::{Deserialize, Serialize};

/// A stable subject identifier scoped to its Target identity issuer.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrincipalRef {
    /// Authority that identifies the subject.
    pub issuer: String,
    /// Opaque identifier assigned by that authority.
    pub subject: String,
}

/// Credential-free authentication evidence recorded by an Execution Hook.
///
/// The enclosing task start event is the immutable reference to this basis.
/// The issuer, subject, and method describe the Target's authentication
/// boundary. Raw credentials and claims supplied as task input have no place
/// in this observation.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TaskAuthentication {
    /// Subject established by the Target's authentication boundary.
    pub principal: PrincipalRef,
    /// Stable identifier for the method the Target actually used.
    pub method: String,
}
