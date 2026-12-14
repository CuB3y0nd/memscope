//! Read the approved declaration without opening its independent reference data.

use memscope_protocol::{RuleExplanation, RuleRef};
use sqlx::PgConnection;

use super::RuleError;
use super::administration::Binding;
use crate::Journal;

/// Verify the source and compiler environment at one exact non-held revision.
pub(crate) async fn visible_rule(
    connection: &mut PgConnection,
    reference: &RuleRef,
) -> Result<(String, RuleExplanation), RuleError> {
    let binding = sqlx::query_as::<_, Binding>(
        "SELECT * FROM rule_bindings
         WHERE rule_id = $1 AND revision::text = $2 AND NOT private",
    )
    .bind(&reference.id)
    .bind(&reference.revision)
    .fetch_optional(connection)
    .await?
    .ok_or(RuleError::NotFound)?;
    let compiled = binding.compile()?;
    let declarations = compiled
        .criterion_source_spans()
        .chain(std::iter::once(compiled.source_span()))
        .map(|span| &binding.rule_source[span])
        .collect::<Vec<_>>();
    let explanation = RuleExplanation {
        declaration: declarations.join("\n\n"),
        criteria: compiled.criteria().map(str::to_owned).collect(),
    };
    Ok((binding.rule_name, explanation))
}

impl Journal {
    /// Read the pinned public declaration used by a rule or a historical check.
    ///
    /// # Errors
    /// Denies unknown permits and unavailable or held revisions. Invalid stored
    /// approvals fail instead of falling back to a different declaration.
    pub async fn rule_explanation(
        &self,
        token: &str,
        reference: &RuleRef,
    ) -> Result<RuleExplanation, RuleError> {
        self.check_actor(token).map_err(|_| RuleError::Forbidden)?;
        let mut connection = self.pool.acquire().await?;
        let (_, explanation) = visible_rule(&mut connection, reference).await?;
        Ok(explanation)
    }
}
