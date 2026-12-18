//! Approved bindings, independently owned references, and checks on actual evidence.

mod access;
mod administration;
mod continuous;
mod evaluation;
mod explanation;
pub(crate) mod finding_explanation;
mod import;
mod planned;
mod profile;
mod qualification;
mod reference;
mod registered;
mod review;
mod workflow;

pub use administration::{CheckAdministration, CheckError};
pub(crate) use explanation::visible_check;
pub(crate) use planned::correlated_start;
pub(crate) use reference::approved as approved_reference;
pub use review::{PendingCheck, VerifiedCheck, VerifiedDecision};

use memscope_protocol::CheckResult;
use sqlx::types::Json;

use crate::{Error, Journal};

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
