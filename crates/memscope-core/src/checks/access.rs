//! Audit identities for the trusted local Workbench and offline evaluation.

use crate::Journal;

use super::RuleError;

/// Authenticated caller of a Journal check or specification operation.
#[derive(Clone)]
pub(super) struct CheckActor {
    /// Identity retained for audit and idempotency.
    pub(super) principal: String,
    /// Offline database administration may handle held evaluation evidence.
    pub(super) owner: bool,
}

impl CheckActor {
    /// Construct the identity for authenticated database administration.
    pub(super) fn owner(principal: String) -> Self {
        Self {
            principal,
            owner: true,
        }
    }
}

impl Journal {
    /// Authenticate the single local operator without opening held evaluation data.
    pub(super) fn workbench_actor(&self, token: &str) -> Result<CheckActor, RuleError> {
        self.authorize_read(token)
            .map_err(|_| RuleError::Forbidden)?;
        Ok(CheckActor {
            principal: "workbench".to_owned(),
            owner: false,
        })
    }
}
