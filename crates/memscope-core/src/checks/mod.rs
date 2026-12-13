//! Independently approved local rules and immutable Selected check results.

mod administration;
mod recall;
mod records;

pub use administration::{RuleAdministration, RuleError};
pub use records::{
    InputApproval, InputProvenance, PreparedRecall, PrivateCheckResult, RecallCheckDetails,
    RecallInputBinding, RecallSelection, VerifiedJudgment,
};

use memscope_protocol::CheckResult;
use sqlx::types::Json;

use crate::{Error, Journal};

impl Journal {
    /// Return an immutable check under this Journal's read grant.
    ///
    /// The check is scoped to the registered Execution Hook and cascades with
    /// its evidence. Revocation stops new checks and preserves existing history.
    ///
    /// # Errors
    ///
    /// Returns Unauthorized before looking up the identifier. An unknown
    /// result or one without current retained evidence returns NotFound.
    pub async fn check_result(&self, token: &str, check_id: &str) -> Result<CheckResult, Error> {
        self.authorize_read(token)?;
        let Json(result) = sqlx::query_scalar::<_, Json<CheckResult>>(
            "SELECT sc.result FROM selected_checks sc
              JOIN journal_sources source USING (source_id)
             WHERE sc.check_id = $1 AND sc.private_selection IS NULL AND source.kind = 'execution'",
        )
        .bind(check_id)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)?;
        Ok(result)
    }
}
