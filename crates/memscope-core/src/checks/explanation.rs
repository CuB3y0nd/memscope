//! Read approved questions without opening their independent reference data.

use memscope_protocol::{CheckExplanation, CheckRef};
use sqlx::PgConnection;

use super::CheckError;
use super::administration::Binding;
use crate::Journal;

/// Resolve the exact public approval, including a retained historical revision.
pub(crate) async fn visible_check(
    connection: &mut PgConnection,
    reference: &CheckRef,
) -> Result<(String, CheckExplanation), CheckError> {
    let binding = sqlx::query_as::<_, Binding>(
        "SELECT * FROM check_bindings
         WHERE approval_id = $1 AND revision::text = $2 AND NOT private",
    )
    .bind(&reference.id)
    .bind(&reference.revision)
    .fetch_optional(connection)
    .await?
    .ok_or(CheckError::NotFound)?;
    binding.verify_definition()?;
    let explanation = CheckExplanation {
        statement: binding
            .profile
            .question(&binding.registered_question)
            .to_owned(),
        preset: binding.profile.preset,
        question: binding.registered_question.0,
        investigation: Some(binding.investigation_settings.0),
        attestation_allowed: binding.attestation_allowed,
        empty_reference_allowed: binding.empty_reference_allowed,
        fact_supply_verified: binding.fact_supply_verified,
    };
    Ok((binding.check_name, explanation))
}

impl Journal {
    /// Read the question and settings used by an approved check.
    ///
    /// # Errors
    /// Denies unknown permits and unavailable or held revisions.
    pub async fn check_explanation(
        &self,
        token: &str,
        reference: &CheckRef,
    ) -> Result<CheckExplanation, CheckError> {
        self.workbench_actor(token)?;
        let mut connection = self.pool.acquire().await?;
        let (_, explanation) = visible_check(&mut connection, reference).await?;
        Ok(explanation)
    }
}
