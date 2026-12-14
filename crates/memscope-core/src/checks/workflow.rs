//! Read-only preparation and atomic registration of authorized checks.

use memscope_protocol::{
    CheckPreparation, CheckRegistration, CheckRule, PrepareCheck, ReferenceInput, RunCheck,
};
use sqlx::PgPool;

use super::access::CheckActor;
use super::administration::{Binding, RuleAdministration, RuleError};
use super::administration::{binding, check_mode, committed, subject};
use super::{evaluation, planned, reference};
use crate::{Error, Journal};

impl Journal {
    /// List only visible active approvals for the local Target. Reading the
    /// rules does not register or execute a check.
    ///
    /// # Errors
    /// Denies unusable credentials and reports storage failure.
    pub async fn check_rules(&self, token: &str) -> Result<Vec<CheckRule>, RuleError> {
        self.check_actor(token).map_err(|_| RuleError::Forbidden)?;
        let rows = sqlx::query_as::<_, (String, String, String, String, String, Option<String>, Option<i64>)>(
            "SELECT rule_id, revision::text, rule_name, source_id, subject_kind, parameter, continuous_through
             FROM rule_bindings WHERE NOT private AND revoked_at IS NULL AND superseded_through IS NULL
             ORDER BY rule_name, rule_id LIMIT 64",
        )
        .fetch_all(&self.pool)
        .await?;
        Ok(rows
            .into_iter()
            .map(
                |(id, revision, name, source_id, subject_kind, parameter, through)| CheckRule {
                    rule: memscope_protocol::RuleRef { id, revision },
                    name,
                    source_id,
                    subject_kind,
                    mode: check_mode(through),
                    parameter,
                },
            )
            .collect())
    }

    /// Read the current eligible subject, input and capabilities.
    ///
    /// # Errors
    /// Rejects unknown or out-of-scope bindings and unauthenticated callers.
    pub async fn prepare_check(
        &self,
        token: &str,
        request: PrepareCheck,
    ) -> Result<CheckPreparation, RuleError> {
        let actor = self
            .check_actor(token)
            .map_err(|_: Error| RuleError::Forbidden)?;
        prepare(&self.pool, &actor, request).await
    }

    /// Register a check from a scoped investigator or reference approver.
    ///
    /// # Errors
    /// Rejects invalid authority, source, input, or optimistic preconditions.
    pub async fn run_check(
        &self,
        token: &str,
        request: RunCheck,
    ) -> Result<CheckRegistration, RuleError> {
        let actor = self.check_actor(token).map_err(|_| RuleError::Forbidden)?;
        run(&self.pool, &actor, request).await
    }
}

impl RuleAdministration {
    /// Prepare through the same Core operation using the Journal owner identity.
    ///
    /// # Errors
    /// Rejects unknown or out-of-scope rule revisions and observations.
    pub async fn prepare(&self, request: PrepareCheck) -> Result<CheckPreparation, RuleError> {
        prepare(&self.pool, &self.actor, request).await
    }

    /// Submit through the same atomic operation used by Workbench.
    ///
    /// # Errors
    /// Rejects stale preconditions, incorrect scope and invalid reference data.
    pub async fn run(&self, request: RunCheck) -> Result<CheckRegistration, RuleError> {
        run(&self.pool, &self.actor, request).await
    }
}

/// Use a read-only snapshot for a consistent, side-effect-free preparation.
async fn prepare(
    pool: &PgPool,
    actor: &CheckActor,
    request: PrepareCheck,
) -> Result<CheckPreparation, RuleError> {
    let mut tx = pool.begin().await?;
    sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        .execute(&mut *tx)
        .await?;
    let approved = binding(&mut tx, actor, &request.rule, false).await?;
    let through = committed(&mut tx).await?;
    let observation = subject(&mut tx, &approved, &request.subject, through).await?;
    let current = reference::current(&mut tx, &request.rule, &request.subject).await?;
    let selection = evaluation::Selection {
        rule: request.rule.clone(),
        subject: request.subject.clone(),
        through,
        input: current.as_ref().map(|value| value.input.clone()),
    };
    let evidence = evaluation::Evidence::read(&mut tx, &selection, &observation, None).await?;
    let gaps = evaluation::gaps(&approved, &observation, current.is_some(), &evidence);
    let reusable = if actor.can_approve && approved.parameter.is_some() {
        reference::reusable(&mut tx, &request.rule).await?
    } else {
        Vec::new()
    };
    let registration = evaluation::latest(&mut tx, &request.rule, &request.subject).await?;
    tx.commit().await?;
    Ok(CheckPreparation {
        rule: summary(&approved, request.rule),
        subject: request.subject,
        current,
        reusable,
        can_run: actor.can_run && approved.superseded_through.is_none(),
        can_approve: actor.can_approve && approved.superseded_through.is_none(),
        attestation_allowed: approved.attestation_allowed,
        empty_reference_allowed: approved.empty_reference_allowed,
        gaps,
        registration,
    })
}

/// Bind the actual authorization, event and reference before any evaluation.
/// Normalized requests retain one registration across exact retries.
async fn run(
    pool: &PgPool,
    actor: &CheckActor,
    request: RunCheck,
) -> Result<CheckRegistration, RuleError> {
    if !actor.can_run || (request.reference.is_some() && !actor.can_approve) {
        return Err(RuleError::Forbidden);
    }
    let fingerprint = evaluation::fingerprint(&request)?;
    let mut tx = pool.begin().await?;
    evaluation::lock_submission(&mut tx, actor, request.request_id).await?;
    let through = committed(&mut tx).await?;
    let approved = binding(&mut tx, actor, &request.rule, true).await?;
    let observation = subject(&mut tx, &approved, &request.subject, through).await?;
    if let Some(existing) =
        evaluation::submission(&mut tx, actor, request.request_id, &fingerprint).await?
    {
        return Ok(existing);
    }
    if approved.superseded_through.is_some() {
        return Err(RuleError::Conflict);
    }
    let current = reference::current(&mut tx, &request.rule, &request.subject).await?;
    let current_input = current.as_ref().map(|value| &value.input);
    if current_input != request.expected_input.as_ref() {
        return Err(RuleError::Conflict);
    }
    let (input, data) = if let Some(proposed) = request.reference {
        if approved.parameter.is_none()
            || !request.confirm_applicability
            || request.replace_existing != current_input.is_some()
        {
            return Err(RuleError::Invalid);
        }
        let (reference, start) = match proposed {
            ReferenceInput::New { texts, source } => (
                reference::approve(&mut tx, actor, &request.rule, &approved, texts, source).await?,
                None,
            ),
            ReferenceInput::Reuse { data } => {
                let start = planned::matching_start(
                    &mut tx,
                    actor,
                    &request.rule,
                    &request.subject,
                    through,
                    &data,
                )
                .await?;
                (
                    reference::approved(&mut tx, &request.rule, &data, start.is_some()).await?,
                    start,
                )
            }
        };
        let input = reference::bind(
            &mut tx,
            actor,
            &request.rule,
            &request.subject,
            current_input,
            &reference.data,
            start.as_deref(),
        )
        .await?;
        (Some(input), Some(reference))
    } else {
        if request.confirm_applicability || request.replace_existing {
            return Err(RuleError::Invalid);
        }
        current.map_or((None, None), |value| {
            (Some(value.input), Some(value.reference))
        })
    };
    let selection = evaluation::Selection {
        rule: request.rule,
        subject: request.subject,
        through,
        input,
    };
    let registration = evaluation::register(
        &mut tx,
        actor,
        &selection,
        &approved,
        &approved.compile()?,
        &observation,
        data.as_ref(),
    )
    .await?;
    evaluation::record_submission(
        &mut tx,
        actor,
        request.request_id,
        &fingerprint,
        &registration,
    )
    .await?;
    tx.commit().await?;
    Ok(registration.receipt())
}

/// Put the immutable revision beside its compiled declaration and actual source.
fn summary(binding: &Binding, rule: memscope_protocol::RuleRef) -> CheckRule {
    CheckRule {
        rule,
        name: binding.rule_name.clone(),
        source_id: binding.source_id.clone(),
        subject_kind: binding.subject_kind.clone(),
        mode: binding.mode(),
        parameter: binding.parameter.clone(),
    }
}
