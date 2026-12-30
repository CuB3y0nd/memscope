//! Approved bindings, independently owned references, and checks on actual evidence.

mod access;
mod administration;
mod profile;
mod qualification;
pub(crate) use qualification::state_transition::evidence as trusted_transition;
mod reference;
mod registration;
pub(crate) mod repair_answer;
pub(crate) mod repair_state;
mod review;
mod submission;

pub(crate) use administration::visible_check;
pub use administration::{CheckAdministration, CheckError};
pub(crate) use reference::approved as approved_reference;
pub(crate) use reference::planned::correlated_start;
pub use review::PendingCheck;
pub(crate) use review::owner_pending;
pub(crate) use review::publication as finding_explanation;

use memscope_protocol::check::CheckResult;
use sqlx::types::Json;

use crate::{Error, Journal};

/// Bound the text materialized for one independent review.
const MAX_REVIEW_BYTES: usize = 64 * 1024;

impl Journal {
    /// Read the immutable public result used by HTTP and MCP.
    ///
    /// # Errors
    /// Requires a Journal read grant. Unknown, pending, and private results
    /// have the same not-found response.
    pub async fn check_result(&self, token: &str, check_id: &str) -> Result<CheckResult, Error> {
        self.authorize_read(token)?;
        let Json(result) = sqlx::query_scalar::<_, Json<CheckResult>>(
            "SELECT a.result FROM check_attempts a
             JOIN check_registrations r USING (registration_id)
             JOIN check_bindings b USING (approval_id)
             WHERE a.attempt_id = $1 AND NOT b.private AND a.result IS NOT NULL",
        )
        .bind(check_id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)?;
        Ok(result)
    }
}

impl CheckAdministration {
    /// Read any retained exact result through the authenticated owner connection.
    ///
    /// # Errors
    /// Reports an unavailable result or storage failure.
    pub async fn read(&self, check_id: &str) -> Result<CheckResult, CheckError> {
        let Json(result) = sqlx::query_scalar::<_, Json<CheckResult>>(
            "SELECT result FROM check_attempts WHERE attempt_id = $1 AND result IS NOT NULL",
        )
        .bind(check_id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(CheckError::NotFound)?;
        Ok(result)
    }
}
