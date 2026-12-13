//! Select exact recall evidence, verify an independent judgment, and store its check.

use std::collections::BTreeSet;
use std::fmt::Write as _;

use memscope_protocol::{EventRef, JournalPosition, Observation};
use memscope_spec::{
    CompiledRule, Evaluation, SatisfactionJudgment, SatisfactionRequest, TextSlots,
};
use serde_json::json;
use sha2::{Digest, Sha256};
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection};
use uuid::Uuid;

use super::administration::{active_rule, observed_subject, valid_basis};
use super::records::{
    InputApproval, PreparedRecall, PrivateCheckResult, RecallCheckDetails, RecallInputBinding,
    RecallSelection, VerifiedJudgment,
};
use super::{RuleAdministration, RuleError};

/// Immutable scope and separate data approval used by the pending check.
#[derive(FromRow)]
struct SelectionRow {
    /// Assigned Check identity.
    check_id: String,
    /// Scoped approved binding.
    rule_id: String,
    /// Recorded source identity.
    source_id: String,
    /// Recorded native operation event.
    event_id: String,
    /// Inclusive storage position frozen before review.
    through: i64,
    /// Bound independent input approval.
    input_id: Option<String>,
    /// Why that independent data applies here.
    applicability_basis: Option<String>,
    /// Evidence supporting complete scope, if verified.
    coverage_basis: Option<String>,
    /// Exact predicate sent to the reviewer, when required.
    request_sha256: Option<String>,
}

impl SelectionRow {
    /// Reconstruct the exact binding and committed cut saved by selection.
    fn into_selection(self) -> Result<RecallSelection, RuleError> {
        Ok(RecallSelection {
            rule_id: self.rule_id,
            subject: EventRef {
                source_id: self.source_id,
                event_id: self.event_id,
            },
            through: JournalPosition::try_from(self.through.to_string())
                .map_err(|_| RuleError::NoCheck)?,
            input: self
                .input_id
                .zip(self.applicability_basis)
                .map(|(input_id, basis)| RecallInputBinding { input_id, basis }),
            coverage_basis: self.coverage_basis,
        })
    }
}

impl RuleAdministration {
    /// Approve one immutable independent collection for an active retrieval rule.
    ///
    /// The owner verifies the source material independently before invoking this
    /// operation. Core records its fixed provenance and enforces the parameter.
    ///
    /// # Errors
    ///
    /// Rejects revoked approvals, undeclared parameters, and invalid or duplicate input.
    pub async fn approve_input(
        &self,
        rule_id: &str,
        input: InputApproval,
    ) -> Result<String, RuleError> {
        const MAX_INPUT_BYTES: usize = 32 * 1024;
        const MAX_TEXT_SLOTS: usize = 64;
        if !valid_basis(&input.provenance.source)
            || !valid_basis(&input.provenance.location)
            || !is_sha256(&input.provenance.sha256)
            || input.texts.len() > MAX_TEXT_SLOTS
            || input.texts.iter().map(String::len).sum::<usize>() > MAX_INPUT_BYTES
        {
            return Err(RuleError::InvalidInput);
        }
        let mut tx = self.pool.begin().await?;
        let source_id: String =
            sqlx::query_scalar("SELECT source_id FROM rule_bindings WHERE rule_id = $1")
                .bind(rule_id)
                .fetch_optional(&mut *tx)
                .await?
                .ok_or(RuleError::NoApproval)?;
        let rule = active_rule(&mut tx, rule_id, &source_id).await?;
        if rule.subject() != "Retrieval" || rule.parameter() != Some(input.parameter.as_str()) {
            return Err(RuleError::InvalidInput);
        }
        let bytes = serde_json::to_vec(&input).map_err(|_| RuleError::InvalidInput)?;
        let fingerprint = Sha256::digest(bytes);
        let input_id = Uuid::new_v4().to_string();
        let inserted = sqlx::query(
            "INSERT INTO rule_input_data (input_id, rule_id, input, fingerprint)
             VALUES ($1, $2, $3, $4) ON CONFLICT (rule_id, fingerprint) DO NOTHING",
        )
        .bind(&input_id)
        .bind(rule_id)
        .bind(Json(input))
        .bind(fingerprint.as_slice())
        .execute(&mut *tx)
        .await?;
        if inserted.rows_affected() == 0 {
            return Err(RuleError::DuplicateInput);
        }
        tx.commit().await?;
        Ok(input_id)
    }

    /// Select one private recall check at a fixed Journal cut.
    ///
    /// Supply only an independently reviewed applicability and coverage basis.
    /// Core resolves the original observation and approved input. Retrying the
    /// same pending selection returns its exact request. A finalized selection
    /// no longer requests evaluation. A check that needs no judgment is stored
    /// immediately, including inconclusive coverage.
    ///
    /// # Errors
    ///
    /// Rejects missing or mismatching prerequisites, duplicate selections with
    /// changed scope, and profiles needing more than one independent judgment.
    pub async fn select_recall(
        &self,
        selection: RecallSelection,
    ) -> Result<PreparedRecall, RuleError> {
        if selection
            .input
            .as_ref()
            .is_some_and(|input| !valid_basis(&input.basis))
            || selection
                .coverage_basis
                .as_deref()
                .is_some_and(|basis| !valid_basis(basis))
        {
            return Err(RuleError::InvalidApproval);
        }
        let mut tx = self.pool.begin().await?;
        let rule = retrieval_rule(&mut tx, &selection).await?;
        let event =
            observed_subject(&mut tx, &selection.subject, selection.through, "retrieval").await?;
        let input_id = selection
            .input
            .as_ref()
            .map(|input| input.input_id.as_str());
        let applicability = selection.input.as_ref().map(|input| input.basis.as_str());
        let inserted = sqlx::query(
            "INSERT INTO selected_retrievals
                (check_id, rule_id, source_id, event_id, input_id, through,
                 applicability_basis, coverage_basis)
             VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
             ON CONFLICT (rule_id, source_id, event_id) DO NOTHING",
        )
        .bind(Uuid::new_v4().to_string())
        .bind(&selection.rule_id)
        .bind(&selection.subject.source_id)
        .bind(&selection.subject.event_id)
        .bind(input_id)
        .bind(selection.through.get())
        .bind(applicability)
        .bind(&selection.coverage_basis)
        .execute(&mut *tx)
        .await?;
        let stored = sqlx::query_as::<_, SelectionRow>(
            "SELECT check_id, rule_id, source_id, event_id, through, input_id,
                    applicability_basis, coverage_basis, request_sha256
             FROM selected_retrievals
             WHERE rule_id = $1 AND source_id = $2 AND event_id = $3 FOR UPDATE",
        )
        .bind(&selection.rule_id)
        .bind(&selection.subject.source_id)
        .bind(&selection.subject.event_id)
        .fetch_one(&mut *tx)
        .await?;
        if stored.through != selection.through.get()
            || stored.input_id.as_deref() != input_id
            || stored.applicability_basis.as_deref() != applicability
            || stored.coverage_basis != selection.coverage_basis
        {
            return Err(RuleError::AlreadySelected);
        }
        let done = read_result(&mut tx, &stored.check_id).await?.is_some();
        if done {
            tx.commit().await?;
            return Ok(PreparedRecall {
                check_id: stored.check_id,
                request_sha256: None,
                request: None,
            });
        }
        let input = input_data(&mut tx, &selection).await?;
        let evaluation = evaluate(&rule, &event, &selection, input.as_ref(), &[])?;
        let (evaluation, request) = pending(evaluation)?;
        let digest = request
            .as_ref()
            .map(|value| request_digest(&selection, value))
            .transpose()?;
        if request.is_none() {
            let result = check_result(&rule, selection, stored.check_id.clone(), evaluation, None);
            save_result(&mut tx, &result).await?;
        } else if inserted.rows_affected() == 1 {
            sqlx::query("UPDATE selected_retrievals SET request_sha256 = $2 WHERE check_id = $1")
                .bind(&stored.check_id)
                .bind(&digest)
                .execute(&mut *tx)
                .await?;
        } else if stored.request_sha256 != digest {
            return Err(RuleError::InvalidJudgment);
        }
        tx.commit().await?;
        Ok(PreparedRecall {
            check_id: stored.check_id,
            request_sha256: digest,
            request,
        })
    }

    /// Resolve the admitted request immediately before an independent review.
    ///
    /// Use the owner connection. Recheck the active rule and its retained
    /// evidence so a cached request cannot dispatch after revocation.
    ///
    /// # Errors
    ///
    /// Rejects missing, revoked or mismatched selections.
    pub async fn prepare_check(&self, check_id: &str) -> Result<PreparedRecall, RuleError> {
        let row = {
            let mut connection = self.pool.acquire().await?;
            load_selection(&mut connection, check_id).await?
        };
        let prepared = self.select_recall(row.into_selection()?).await?;
        if prepared.check_id != check_id {
            return Err(RuleError::NoCheck);
        }
        Ok(prepared)
    }

    /// Revalidate the frozen request and record the owner-reviewed judgment.
    ///
    /// The reviewed predicate is consumed by the shared MemSpec evaluator.
    /// A provider candidate alone cannot become a verified check. Retries of
    /// an identical judgment return the original result without overwriting it.
    ///
    /// # Errors
    ///
    /// Rejects revoked approval, erased prerequisites, changed verdicts and
    /// mismatched request digests or witness positions.
    pub async fn verify_check(
        &self,
        check_id: &str,
        judgment: VerifiedJudgment,
    ) -> Result<PrivateCheckResult, RuleError> {
        let mut tx = self.pool.begin().await?;
        let row = load_selection(&mut tx, check_id).await?;
        if row.request_sha256.as_ref() != Some(&judgment.request_sha256)
            || !valid_basis(&judgment.basis)
        {
            return Err(RuleError::InvalidJudgment);
        }
        let selection = row.into_selection()?;
        let rule = retrieval_rule(&mut tx, &selection).await?;
        let event =
            observed_subject(&mut tx, &selection.subject, selection.through, "retrieval").await?;
        sqlx::query_scalar::<_, String>(
            "SELECT check_id FROM selected_retrievals WHERE check_id = $1 FOR UPDATE",
        )
        .bind(check_id)
        .fetch_one(&mut *tx)
        .await?;
        if let Some(existing) = read_result(&mut tx, check_id).await? {
            if existing.details.judgment.as_ref() != Some(&judgment) {
                return Err(RuleError::InvalidJudgment);
            }
            return Ok(existing);
        }
        let input = input_data(&mut tx, &selection).await?;
        let (_, Some(request)) =
            pending(evaluate(&rule, &event, &selection, input.as_ref(), &[])?)?
        else {
            return Err(RuleError::InvalidJudgment);
        };
        if request_digest(&selection, &request)? != judgment.request_sha256
            || !witnesses_valid(&judgment, request.actual.len())
        {
            return Err(RuleError::InvalidJudgment);
        }
        let evaluation = evaluate(
            &rule,
            &event,
            &selection,
            input.as_ref(),
            &[SatisfactionJudgment {
                request,
                holds: judgment.holds,
            }],
        )?;
        if !evaluation.semantic_requests.is_empty() {
            return Err(RuleError::Unsupported);
        }
        let result = check_result(
            &rule,
            selection,
            check_id.to_owned(),
            evaluation,
            Some(judgment),
        );
        save_result(&mut tx, &result).await?;
        tx.commit().await?;
        Ok(result)
    }

    /// Read a retained result only through the Journal owner's connection.
    ///
    /// # Errors
    ///
    /// Rejects pending, unknown and removed private results.
    pub async fn read_private_check(
        &self,
        check_id: &str,
    ) -> Result<PrivateCheckResult, RuleError> {
        let mut connection = self.pool.acquire().await?;
        read_result(&mut connection, check_id)
            .await?
            .ok_or(RuleError::NoCheck)
    }
}

/// Match the exact selected source and immutable active retrieval binding.
async fn retrieval_rule(
    connection: &mut PgConnection,
    selection: &RecallSelection,
) -> Result<CompiledRule, RuleError> {
    let rule = active_rule(connection, &selection.rule_id, &selection.subject.source_id).await?;
    if rule.subject() != "Retrieval" {
        return Err(RuleError::Unsupported);
    }
    Ok(rule)
}

/// Read a private selection by its exact opaque identity.
async fn load_selection(
    connection: &mut PgConnection,
    check_id: &str,
) -> Result<SelectionRow, RuleError> {
    sqlx::query_as::<_, SelectionRow>(
        "SELECT check_id, rule_id, source_id, event_id, through, input_id,
                applicability_basis, coverage_basis, request_sha256
         FROM selected_retrievals WHERE check_id = $1",
    )
    .bind(check_id)
    .fetch_optional(connection)
    .await?
    .ok_or(RuleError::NoCheck)
}

/// Read the same rule-scoped approval and prevent erasure during evaluation.
async fn input_data(
    connection: &mut PgConnection,
    selection: &RecallSelection,
) -> Result<Option<InputApproval>, RuleError> {
    let Some(binding) = &selection.input else {
        return Ok(None);
    };
    let Json(input) = sqlx::query_scalar::<_, Json<InputApproval>>(
        "SELECT input FROM rule_input_data WHERE input_id = $1 AND rule_id = $2 FOR SHARE",
    )
    .bind(&binding.input_id)
    .bind(&selection.rule_id)
    .fetch_optional(connection)
    .await?
    .ok_or(RuleError::InvalidInput)?;
    Ok(Some(input))
}

/// Feed frozen actual and independent text to the same compiled rule as offline checks.
fn evaluate(
    rule: &CompiledRule,
    event: &Observation,
    selection: &RecallSelection,
    input: Option<&InputApproval>,
    judgments: &[SatisfactionJudgment],
) -> Result<Evaluation, RuleError> {
    let texts = input.map(|input| {
        input
            .texts
            .iter()
            .map(|value| Some(value.as_str()))
            .collect::<Vec<_>>()
    });
    Ok(rule.evaluate_retrieval(
        Some((&selection.subject.source_id, event)),
        selection.coverage_basis.is_some(),
        texts.as_deref().map(|items| TextSlots {
            items,
            complete: true,
        }),
        judgments,
    )?)
}

/// This slice admits one bounded external predicate for each check.
fn pending(
    mut evaluation: Evaluation,
) -> Result<(Evaluation, Option<SatisfactionRequest>), RuleError> {
    if evaluation.semantic_requests.len() > 1 {
        return Err(RuleError::Unsupported);
    }
    let request = evaluation.semantic_requests.pop();
    Ok((evaluation, request))
}

/// Commit the exact request and its authorized historical and independent scope.
fn request_digest(
    selection: &RecallSelection,
    request: &SatisfactionRequest,
) -> Result<String, RuleError> {
    let bytes = serde_json::to_vec(&json!({
        "rule_id": selection.rule_id,
        "subject": selection.subject,
        "through": selection.through,
        "input_id": selection.input.as_ref().map(|input| &input.input_id),
        "request": request
    }))
    .map_err(|_| RuleError::InvalidJudgment)?;
    let mut digest = String::with_capacity(64);
    for byte in Sha256::digest(bytes) {
        write!(digest, "{byte:02x}").map_err(|_| RuleError::InvalidJudgment)?;
    }
    Ok(digest)
}

/// Reject ambiguous or fabricated positive witnesses.
fn witnesses_valid(judgment: &VerifiedJudgment, slots: usize) -> bool {
    if judgment.holds != Some(true) || slots == 0 {
        return judgment.witnesses.is_empty();
    }
    !judgment.witnesses.is_empty()
        && judgment.witnesses.iter().all(|index| *index < slots)
        && judgment.witnesses.iter().collect::<BTreeSet<_>>().len() == judgment.witnesses.len()
}

/// Verify that a source fingerprint uses the canonical SHA-256 representation.
fn is_sha256(text: &str) -> bool {
    text.len() == 64
        && text
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

/// Build the retained result without duplicating the private input or actual text.
fn check_result(
    rule: &CompiledRule,
    selection: RecallSelection,
    check_id: String,
    evaluation: Evaluation,
    judgment: Option<VerifiedJudgment>,
) -> PrivateCheckResult {
    PrivateCheckResult {
        check_id,
        rule_id: selection.rule_id,
        rule_name: rule.name().to_owned(),
        subject: selection.subject,
        through: selection.through,
        checked_at: jiff::Timestamp::now().to_string(),
        outcome: evaluation.outcome,
        requirements: evaluation.requirements,
        details: RecallCheckDetails {
            input_id: selection.input.as_ref().map(|input| input.input_id.clone()),
            applicability_basis: selection.input.map(|input| input.basis),
            coverage_basis: selection.coverage_basis,
            evaluation_steps: evaluation.steps,
            judgment,
        },
    }
}

/// Publish to the one results store while retaining the private ownership chain.
async fn save_result(
    connection: &mut PgConnection,
    result: &PrivateCheckResult,
) -> Result<(), RuleError> {
    sqlx::query(
        "INSERT INTO selected_checks (check_id, rule_id, source_id, event_id, result, private_selection)
         VALUES ($1, $2, $3, $4, $5, $1)",
    )
    .bind(&result.check_id)
    .bind(&result.rule_id)
    .bind(&result.subject.source_id)
    .bind(&result.subject.event_id)
    .bind(Json(result))
    .execute(connection)
    .await?;
    Ok(())
}

/// Resolve only private results through the owning administrative connection.
async fn read_result(
    connection: &mut PgConnection,
    check_id: &str,
) -> Result<Option<PrivateCheckResult>, RuleError> {
    let row = sqlx::query_scalar::<_, Json<PrivateCheckResult>>(
        "SELECT result FROM selected_checks WHERE private_selection = $1",
    )
    .bind(check_id)
    .fetch_optional(connection)
    .await?;
    Ok(row.map(|Json(result)| result))
}
