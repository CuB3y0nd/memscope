//! Frozen check attempts, independent judgments, and durable submission receipts.

mod specification;

use std::collections::BTreeSet;

use memscope_protocol::{
    ApprovedReference, CheckOutcome, CheckRegistration, CheckResult, CheckStatus, EventRef,
    FindingExplanation, Observation, ObservationEvent, RuleInputRef, RuleRef, SemanticJudgment,
    SemanticRequest,
};
use memscope_spec::CompiledRule;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use sqlx::types::Json;
use sqlx::{FromRow, PgConnection};
use uuid::Uuid;

use super::access::CheckActor;
use super::administration::{
    Binding, RuleAdministration, RuleError, binding, position, subject, valid_text,
};
use super::{context, finding_explanation, mutation, reference, source_fidelity};

/// A fixed product check or a currently approved specification.
pub(super) enum Evaluator {
    SourceFidelity(memscope_protocol::CheckQuestion),
    Specification(Box<CompiledRule>),
}

impl Binding {
    pub(super) fn evaluator(&self) -> Result<Evaluator, RuleError> {
        match self.registered_check.as_deref() {
            Some(source_fidelity::NAME) => self
                .registered_question
                .as_ref()
                .map(|question| Evaluator::SourceFidelity(question.0.clone()))
                .ok_or(RuleError::Unsupported),
            None => Ok(Evaluator::Specification(Box::new(self.compile()?))),
            Some(_) => Err(RuleError::Unsupported),
        }
    }
}

/// Evaluation output shared by registration, independent review, and publication.
pub(super) struct Decision {
    pub(super) outcome: CheckOutcome,
    pub(super) requirements: Vec<Option<bool>>,
    pub(super) semantic_requests: Vec<SemanticRequest>,
    gaps: Vec<String>,
}

impl Decision {
    pub(super) fn outcome(outcome: CheckOutcome) -> Self {
        Self {
            outcome,
            requirements: Vec::new(),
            semantic_requests: Vec::new(),
            gaps: Vec::new(),
        }
    }
}

/// A check revision fixed to its exact observed event, authorization and input.
#[derive(Serialize)]
pub(super) struct Selection {
    /// Approved binding.
    pub(super) rule: RuleRef,
    /// Actual subject.
    pub(super) subject: EventRef,
    /// Core-selected committed Journal cut.
    pub(super) through: i64,
    /// Applicable independent input, if available.
    pub(super) input: Option<RuleInputRef>,
}

/// Core-resolved coverage and text for one exact check selection.
pub(super) struct Evidence<'a> {
    recall_complete: bool,
    snapshot: Option<Vec<Option<String>>>,
    context: Option<Vec<&'a str>>,
    mutation: Option<mutation::DirectInputs>,
}

impl<'a> Evidence<'a> {
    /// Resolve context and snapshot evidence at the fixed cut. A pending
    /// attempt also retains its initial native recall qualification.
    pub(super) async fn read(
        tx: &mut PgConnection,
        selection: &Selection,
        event: &'a Observation,
        stored_recall: Option<bool>,
    ) -> Result<Self, RuleError> {
        let recall_complete = match stored_recall {
            Some(complete) => complete,
            None => recall_complete(tx, &selection.subject, selection.through, event).await?,
        };
        Ok(Self {
            recall_complete,
            snapshot: snapshot_texts(tx, &selection.subject, event).await?,
            mutation: mutation::read(tx, &selection.subject, selection.through, event).await?,
            context: context::memory_texts(
                tx,
                &selection.subject,
                selection.through,
                event,
                selection.input.as_ref(),
            )
            .await?,
        })
    }
}

/// Public registration fields and their storage identity for idempotency.
#[derive(FromRow)]
pub(super) struct Attempt {
    /// Immutable attempt ID, exposed as CheckId only after evaluation.
    attempt_id: String,
    /// Logical rule and subject identity.
    registration_id: String,
    /// Current selected revision may have no input.
    input_id: Option<String>,
    /// Revision of the bound input.
    input_revision: Option<i64>,
    /// Pending independent work.
    job_id: Option<String>,
    /// A completed attempt retains its original result.
    evaluated: bool,
}

impl Attempt {
    /// Build a receipt without exposing pending text, evaluator or hidden data.
    pub(super) fn receipt(&self) -> CheckRegistration {
        CheckRegistration {
            id: self.registration_id.clone(),
            input: rule_input(self.input_id.clone(), self.input_revision),
            check_id: self.evaluated.then(|| self.attempt_id.clone()),
            job_id: self.job_id.clone(),
            status: if self.evaluated {
                CheckStatus::Evaluated
            } else {
                CheckStatus::Pending
            },
        }
    }
}

/// Owner-only semantic workload for the frozen attempted check.
#[derive(Serialize)]
pub struct PendingCheck {
    /// Durable work identity.
    pub job_id: String,
    /// Exact approved rule revision.
    pub rule: RuleRef,
    /// Authorized observation selected for this check.
    pub subject: EventRef,
    /// Committed evidence boundary fixed by Core.
    pub through: memscope_protocol::JournalPosition,
    /// Exact independent reference data behind the selected input.
    pub data: Option<memscope_protocol::RuleInputDataRef>,
    /// Digest binding the complete predicate list to the approved selection.
    pub request_sha256: String,
    /// Exact ordered predicates with original data slots.
    pub requests: Vec<SemanticRequest>,
}

/// An independently verified batch for an exact pending request.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct VerifiedCheck {
    /// Fingerprint returned by the owner-only preparation.
    pub request_sha256: String,
    /// Decisions in the frozen request order.
    pub decisions: Vec<VerifiedDecision>,
    /// Additional text explicitly approved for readers of a public write violation.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub publication: Option<FindingExplanation>,
}

/// Verified evidence sufficiency of one semantic predicate.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct VerifiedDecision {
    /// True, false or unresolved after independent review.
    pub holds: Option<bool>,
    /// Actual evidence positions used to establish positive support.
    pub witnesses: Vec<usize>,
    /// The verifier's independent reason and evidence basis.
    pub basis: String,
}

/// Job identity and the exact inputs originally chosen by Core.
#[derive(FromRow)]
struct Job {
    /// Assigned immutable result ID.
    attempt_id: String,
    /// Approved binding identity.
    rule_id: String,
    /// Approved binding revision.
    rule_revision: i64,
    /// Original source.
    source_id: String,
    /// Original event.
    event_id: String,
    /// Fixed committed evidence boundary.
    through: i64,
    /// Applicable data and its fixed revision.
    input_id: Option<String>,
    /// Input revision, when bound.
    input_revision: Option<i64>,
    /// Independently verified scope for the native response.
    recall_complete: bool,
    /// Fingerprint of the pending demands.
    request_digest: Vec<u8>,
    /// The completed result, when present.
    result: Option<Json<CheckResult>>,
}

/// Bind a recorded data revision without guessing a missing partial identity.
fn rule_input(id: Option<String>, revision: Option<i64>) -> Option<RuleInputRef> {
    id.zip(revision).map(|(id, revision)| RuleInputRef {
        id,
        revision: revision.to_string(),
    })
}

/// Fingerprint the normalized request and its exact serialized field values.
pub(super) fn fingerprint(value: &impl Serialize) -> Result<[u8; 32], RuleError> {
    Ok(Sha256::digest(serde_json::to_vec(value)?).into())
}

/// Serialize retries even when the same request ID names two different rules.
pub(super) async fn lock_submission(
    tx: &mut PgConnection,
    actor: &CheckActor,
    request_id: Uuid,
) -> Result<(), RuleError> {
    sqlx::query("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))")
        .bind(format!("{}:{request_id}", actor.principal))
        .execute(tx)
        .await?;
    Ok(())
}

/// Recover the original submission after checking current authority.
pub(super) async fn submission(
    tx: &mut PgConnection,
    actor: &CheckActor,
    request_id: Uuid,
    fingerprint: &[u8],
) -> Result<Option<CheckRegistration>, RuleError> {
    let stored: Option<(Vec<u8>, String)> = sqlx::query_as(
        "SELECT fingerprint, attempt_id FROM check_submissions WHERE actor = $1 AND request_id = $2",
    ).bind(&actor.principal).bind(request_id).fetch_optional(&mut *tx).await?;
    let Some((digest, id)) = stored else {
        return Ok(None);
    };
    if digest != fingerprint {
        return Err(RuleError::Conflict);
    }
    let attempt = sqlx::query_as::<_, Attempt>(
        "SELECT attempt_id, registration_id, input_id, input_revision, job_id, result IS NOT NULL AS evaluated
         FROM check_attempts WHERE attempt_id = $1",
    ).bind(id).fetch_one(tx).await?;
    Ok(Some(attempt.receipt()))
}

/// Keep the receipt in the same transaction as approval and registration.
pub(super) async fn record_submission(
    tx: &mut PgConnection,
    actor: &CheckActor,
    id: Uuid,
    fingerprint: &[u8],
    attempt: &Attempt,
) -> Result<(), RuleError> {
    sqlx::query("INSERT INTO check_submissions VALUES ($1, $2, $3, $4)")
        .bind(&actor.principal)
        .bind(id)
        .bind(fingerprint)
        .bind(&attempt.attempt_id)
        .execute(tx)
        .await?;
    Ok(())
}

/// Read the latest registration for a previously authorized rule and subject.
pub(super) async fn latest(
    tx: &mut PgConnection,
    rule: &RuleRef,
    subject: &EventRef,
) -> Result<Option<CheckRegistration>, RuleError> {
    let attempt = sqlx::query_as::<_, Attempt>(
        "SELECT a.attempt_id, a.registration_id, a.input_id, a.input_revision, a.job_id, a.result IS NOT NULL AS evaluated
         FROM check_registrations r JOIN check_attempts a USING (registration_id)
         WHERE r.rule_id = $1 AND r.source_id = $2 AND r.event_id = $3
         ORDER BY a.input_revision DESC NULLS LAST, a.created_at DESC, a.attempt_id DESC LIMIT 1",
    ).bind(&rule.id).bind(&subject.source_id).bind(&subject.event_id).fetch_optional(tx).await?;
    Ok(attempt.map(|attempt| attempt.receipt()))
}

/// Register the actual subject before running the pure evaluator.
/// An existing input revision keeps its selected attempt and result.
pub(super) async fn register(
    tx: &mut PgConnection,
    actor: &CheckActor,
    selection: &Selection,
    approved: &Binding,
    evaluator: &Evaluator,
    observation: &Observation,
    data: Option<&ApprovedReference>,
) -> Result<Attempt, RuleError> {
    sqlx::query(
        "INSERT INTO check_registrations (registration_id, rule_id, source_id, event_id, selected_by)
         VALUES ($1, $2, $3, $4, $5) ON CONFLICT (rule_id, source_id, event_id) DO NOTHING",
    ).bind(Uuid::new_v4().to_string()).bind(&selection.rule.id).bind(&selection.subject.source_id)
        .bind(&selection.subject.event_id).bind(&actor.principal).execute(&mut *tx).await?;
    let registration: String = sqlx::query_scalar(
        "SELECT registration_id FROM check_registrations WHERE rule_id = $1 AND source_id = $2 AND event_id = $3",
    ).bind(&selection.rule.id).bind(&selection.subject.source_id).bind(&selection.subject.event_id)
        .fetch_one(&mut *tx).await?;
    let input = selection.input.as_ref();
    let revision = input
        .map(|input| input.revision.parse::<i64>())
        .transpose()
        .map_err(|_| RuleError::Invalid)?;
    let evidence = if matches!(evaluator, Evaluator::SourceFidelity(_)) {
        Some(Evidence::read(tx, selection, observation, None).await?)
    } else {
        None
    };
    let evidence_digest = evidence
        .as_ref()
        .map(|evidence| {
            fingerprint(
                &evidence
                    .mutation
                    .as_ref()
                    .map(|input| (&input.claim, &input.slots)),
            )
        })
        .transpose()?;
    let digest = evidence_digest.as_ref().map(|value| value.as_slice());
    let existing = sqlx::query_as::<_, Attempt>(
        "SELECT attempt_id, registration_id, input_id, input_revision, job_id, result IS NOT NULL AS evaluated
         FROM check_attempts WHERE registration_id = $1
           AND input_id IS NOT DISTINCT FROM $2 AND input_revision IS NOT DISTINCT FROM $3
           AND evidence_digest IS NOT DISTINCT FROM $4",
    ).bind(&registration).bind(input.map(|input| &input.id)).bind(revision)
        .bind(digest)
        .fetch_optional(&mut *tx).await?;
    if let Some(existing) = existing {
        return Ok(existing);
    }
    let evidence = match evidence {
        Some(evidence) => evidence,
        None => Evidence::read(tx, selection, observation, None).await?,
    };
    let evaluation = evaluate(
        evaluator,
        selection,
        approved,
        observation,
        data,
        &evidence,
        &[],
    )?;
    let request_digest = (!evaluation.semantic_requests.is_empty())
        .then(|| fingerprint(&(selection, &evaluation.semantic_requests)))
        .transpose()?;
    let attempt_id = Uuid::new_v4().to_string();
    let job_id = request_digest.as_ref().map(|_| Uuid::new_v4().to_string());
    let result = if request_digest.is_none() {
        Some(result(
            &attempt_id,
            selection,
            approved,
            observation,
            &evidence,
            evaluation,
        )?)
    } else {
        None
    };
    let complete = evidence.recall_complete;
    sqlx::query(
        "INSERT INTO check_attempts
            (attempt_id, registration_id, input_id, input_revision, through, recall_complete, request_digest, result, job_id, evidence_digest)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)",
    ).bind(&attempt_id).bind(&registration).bind(input.map(|input| &input.id)).bind(revision)
        .bind(selection.through).bind(complete).bind(request_digest.as_ref().map(|digest| digest.as_slice()))
        .bind(result.as_ref().map(Json)).bind(&job_id).bind(digest).execute(&mut *tx).await?;
    if let Some(result) = &result {
        crate::findings::record(tx, result, approved.private).await?;
    }
    Ok(Attempt {
        attempt_id,
        registration_id: registration,
        input_id: input.map(|input| input.id.clone()),
        input_revision: revision,
        job_id,
        evaluated: result.is_some(),
    })
}

/// Resolve the exact ordered positive member observations of an admitted anchor.
/// Missing, erased, or mismatched members retain their slots as unavailable.
pub(super) async fn snapshot_texts(
    tx: &mut PgConnection,
    subject: &EventRef,
    observation: &Observation,
) -> Result<Option<Vec<Option<String>>>, RuleError> {
    let ObservationEvent::StateObserved {
        members: Some(members),
        ..
    } = &observation.payload
    else {
        return Ok(None);
    };
    let texts: Vec<Option<String>> = sqlx::query_scalar(
        "SELECT content.body
         FROM journal_events anchor
         CROSS JOIN unnest($3::text[]) WITH ORDINALITY member(id, slot)
         LEFT JOIN journal_events record ON record.source_id = anchor.source_id
           AND record.event_id = member.id AND record.position < anchor.position
           AND record.observation #>> '{payload,kind}' = 'state_observed'
           AND record.observation #> '{payload,snapshot}' = anchor.observation #> '{payload,snapshot}'
         LEFT JOIN memory_version_content content ON content.source_id = record.source_id
           AND content.position = record.position
         WHERE anchor.source_id = $1 AND anchor.event_id = $2
         ORDER BY member.slot",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(members)
    .fetch_all(tx)
    .await?;
    Ok((texts.len() == members.len()).then_some(texts))
}

/// A complete empty snapshot is distinct from a missing inventory or member body.
fn snapshot_complete(texts: Option<&[Option<String>]>) -> bool {
    texts.is_some_and(|items| items.iter().all(Option::is_some))
}

/// Confirm a qualified full return and exclude affecting capture gaps.
/// The recorded hit count alone makes no completeness claim.
pub(super) async fn recall_complete(
    tx: &mut PgConnection,
    subject: &EventRef,
    through: i64,
    observation: &Observation,
) -> Result<bool, RuleError> {
    if !matches!(observation.payload, ObservationEvent::Retrieval { .. }) {
        return Ok(false);
    }
    Ok(sqlx::query_scalar(
        "SELECT COALESCE(s.backend_profile -> 'observations' ? 'recall', false)
         AND NOT EXISTS (
            SELECT 1 FROM journal_capture_gaps g
            WHERE g.source_id = s.source_id AND g.position <= $2
              AND (g.report ->> 'session_id' IS NULL OR g.report ->> 'session_id' = $3)
              AND (g.report ->> 'run_id' IS NULL OR g.report ->> 'run_id' = $4)
         ) FROM journal_sources s WHERE source_id = $1",
    )
    .bind(&subject.source_id)
    .bind(through)
    .bind(observation.session_id.as_deref())
    .bind(observation.run_id.as_deref())
    .fetch_one(tx)
    .await?)
}

/// Report gaps in plain terms for the pinned subject and its actually admitted inputs.
pub(super) fn gaps(
    binding: &Binding,
    observation: &Observation,
    has_input: bool,
    evidence: &Evidence<'_>,
) -> Vec<String> {
    let mut gaps = Vec::new();
    if binding.parameter.is_some() && !has_input {
        gaps.push("No approved reference applies to this observation.".into());
    }
    if matches!(observation.payload, ObservationEvent::Retrieval { .. })
        && !evidence.recall_complete
    {
        gaps.push("The complete native recall response has not been verified.".into());
    }
    if matches!(observation.payload, ObservationEvent::StateObserved { .. })
        && !snapshot_complete(evidence.snapshot.as_deref())
    {
        gaps.push(
            "The complete snapshot and all member bodies are required for a state check.".into(),
        );
    }
    if matches!(observation.payload, ObservationEvent::ContextUse { .. })
        && evidence.context.is_none()
    {
        gaps.push(
            "The selected model invocation or its complete memory mapping could not be verified."
                .into(),
        );
    }
    if matches!(
        observation.payload,
        ObservationEvent::Mutation {
            change: memscope_protocol::MutationKind::Write,
            ..
        }
    ) && evidence.mutation.is_none()
    {
        gaps.push(
            "The recorded memory or its complete direct inputs could not be verified.".into(),
        );
    }
    if let ObservationEvent::TaskResult { output, .. } = &observation.payload
        && binding.parameter.is_some()
        && output
            .as_ref()
            .and_then(serde_json::Value::as_str)
            .is_none()
    {
        gaps.push("The recorded task result has no complete plain-text output.".into());
    }
    gaps
}

/// Evaluate an authorized observation through its approved definition.
fn evaluate(
    evaluator: &Evaluator,
    selection: &Selection,
    approved: &Binding,
    observation: &Observation,
    data: Option<&ApprovedReference>,
    evidence: &Evidence<'_>,
    judgments: &[SemanticJudgment],
) -> Result<Decision, RuleError> {
    match evaluator {
        Evaluator::SourceFidelity(question) => Ok(source_fidelity::evaluate(
            question,
            observation,
            evidence.mutation.as_ref(),
            judgments,
        )),
        Evaluator::Specification(rule) => specification::evaluate(
            rule,
            selection,
            approved,
            observation,
            data,
            evidence,
            judgments,
        ),
    }
}

/// Keep check summaries generic and preserve the frozen evidence references.
fn result(
    id: &str,
    selection: &Selection,
    binding: &Binding,
    observation: &Observation,
    evidence: &Evidence<'_>,
    evaluation: Decision,
) -> Result<CheckResult, RuleError> {
    let mut gaps = gaps(binding, observation, selection.input.is_some(), evidence);
    gaps.extend(evaluation.gaps);
    if gaps.is_empty() && evaluation.outcome == memscope_protocol::CheckOutcome::Inconclusive {
        gaps.push("The available evidence did not decide the rule.".into());
    }
    Ok(CheckResult {
        check_id: id.to_owned(),
        rule: selection.rule.clone(),
        rule_name: binding.rule_name.clone(),
        subject: selection.subject.clone(),
        through: position(selection.through)?,
        checked_at: jiff::Timestamp::now().to_string(),
        input: selection.input.clone(),
        outcome: evaluation.outcome,
        requirements: evaluation.requirements,
        gaps,
    })
}

impl RuleAdministration {
    /// Refresh an owner-authorized pending job and freeze the actual text handed to evaluation.
    ///
    /// # Errors
    /// Denies a revoked approval, concluded work or changed evidence.
    pub async fn pending(&self, job_id: &str) -> Result<PendingCheck, RuleError> {
        let mut tx = self.pool.begin().await?;
        let job = load_job(&mut tx, job_id).await?;
        if job.result.is_some() {
            return Err(RuleError::Conflict);
        }
        let (selection, approved, event, data) = job.evidence(&mut tx, &self.actor, false).await?;
        let evaluator = approved.evaluator()?;
        let evidence =
            Evidence::read(&mut tx, &selection, &event, Some(job.recall_complete)).await?;
        let evaluation = evaluate(
            &evaluator,
            &selection,
            &approved,
            &event,
            data.as_ref(),
            &evidence,
            &[],
        )?;
        let digest = job.digest(&selection, &evaluation.semantic_requests)?;
        Ok(PendingCheck {
            job_id: job_id.to_owned(),
            rule: selection.rule,
            subject: selection.subject,
            through: position(selection.through)?,
            data: data.map(|reference| reference.data),
            request_sha256: digest,
            requests: evaluation.semantic_requests,
        })
    }

    /// Verify an explicit independent judgment and store the original rule result.
    ///
    /// # Errors
    /// Denies stale or unsupported judgments, revoked bindings and unknown jobs.
    pub async fn verify(
        &self,
        job_id: &str,
        verified: VerifiedCheck,
    ) -> Result<CheckResult, RuleError> {
        let mut tx = self.pool.begin().await?;
        let job = load_job(&mut tx, job_id).await?;
        let (selection, approved, event, data) = job.evidence(&mut tx, &self.actor, true).await?;
        let job = load_job(&mut tx, job_id).await?;
        let evaluator = approved.evaluator()?;
        let evidence =
            Evidence::read(&mut tx, &selection, &event, Some(job.recall_complete)).await?;
        let first = evaluate(
            &evaluator,
            &selection,
            &approved,
            &event,
            data.as_ref(),
            &evidence,
            &[],
        )?;
        if verified.request_sha256 != job.digest(&selection, &first.semantic_requests)?
            || verified.decisions.len() != first.semantic_requests.len()
        {
            return Err(RuleError::InvalidJudgment);
        }
        let proof = serde_json::json!({ "reviewer": self.actor.principal, "method": "independent_review", "verification": verified });
        if let Some(Json(existing)) = job.result {
            let stored: Json<serde_json::Value> =
                sqlx::query_scalar("SELECT proof FROM check_attempts WHERE attempt_id = $1")
                    .bind(&job.attempt_id)
                    .fetch_one(&mut *tx)
                    .await?;
            if stored.0 == proof {
                return Ok(existing);
            }
            return Err(RuleError::Conflict);
        }
        let judgments = first
            .semantic_requests
            .into_iter()
            .zip(verified.decisions.iter())
            .map(|(request, decision)| {
                let slots = request.actual().slots();
                if !valid_text(&decision.basis, 1024)
                    || decision.witnesses.iter().any(|index| *index >= slots)
                    || decision.witnesses.iter().collect::<BTreeSet<_>>().len()
                        != decision.witnesses.len()
                    || (!decision.witnesses.is_empty())
                        != (decision.holds == Some(true) && slots > 0)
                {
                    return Err(RuleError::InvalidJudgment);
                }
                Ok(SemanticJudgment {
                    request,
                    holds: decision.holds,
                })
            })
            .collect::<Result<Vec<_>, _>>()?;
        let evaluation = evaluate(
            &evaluator,
            &selection,
            &approved,
            &event,
            data.as_ref(),
            &evidence,
            &judgments,
        )?;
        if !evaluation.semantic_requests.is_empty() {
            return Err(RuleError::Unsupported);
        }
        let result = result(
            &job.attempt_id,
            &selection,
            &approved,
            &event,
            &evidence,
            evaluation,
        )?;
        if let Some(explanation) = &verified.publication
            && (approved.private
                || result.outcome != CheckOutcome::Violated
                || !evidence
                    .mutation
                    .as_ref()
                    .is_some_and(|input| finding_explanation::matches(explanation, input)))
        {
            return Err(RuleError::InvalidJudgment);
        }
        sqlx::query("UPDATE check_attempts SET result = $2, proof = $3 WHERE attempt_id = $1")
            .bind(&job.attempt_id)
            .bind(Json(&result))
            .bind(Json(proof))
            .execute(&mut *tx)
            .await?;
        crate::findings::record(&mut tx, &result, approved.private).await?;
        tx.commit().await?;
        Ok(result)
    }
}

/// Resolve one durable job without accepting text or decisions from browser data.
async fn load_job(tx: &mut PgConnection, id: &str) -> Result<Job, RuleError> {
    sqlx::query_as(
        "SELECT a.attempt_id, r.rule_id, b.revision AS rule_revision, r.source_id, r.event_id, a.through,
                a.input_id, a.input_revision, a.recall_complete, a.request_digest, a.result
         FROM check_attempts a JOIN check_registrations r USING (registration_id)
         JOIN rule_bindings b USING (rule_id) WHERE a.job_id = $1",
    ).bind(id).fetch_optional(tx).await?.ok_or(RuleError::NotFound)
}

impl Job {
    /// Reauthorize and resolve the original rule, event and approved input revision.
    async fn evidence(
        &self,
        tx: &mut PgConnection,
        actor: &CheckActor,
        lock: bool,
    ) -> Result<(Selection, Binding, Observation, Option<ApprovedReference>), RuleError> {
        let selection = Selection {
            rule: RuleRef {
                id: self.rule_id.clone(),
                revision: self.rule_revision.to_string(),
            },
            subject: EventRef {
                source_id: self.source_id.clone(),
                event_id: self.event_id.clone(),
            },
            through: self.through,
            input: rule_input(self.input_id.clone(), self.input_revision),
        };
        let approved = binding(tx, actor, &selection.rule, lock).await?;
        let event = subject(tx, &approved, &selection.subject, selection.through).await?;
        let data = match &selection.input {
            Some(input) => Some(reference::bound(tx, &selection.rule, input).await?),
            None => None,
        };
        Ok((selection, approved, event, data))
    }

    /// Reject a changed draft, input or observation before dispatch or result storage.
    fn digest(
        &self,
        selection: &Selection,
        requests: &[SemanticRequest],
    ) -> Result<String, RuleError> {
        let digest = fingerprint(&(selection, requests))?;
        if self.request_digest != digest {
            return Err(RuleError::InvalidJudgment);
        }
        Ok(digest.iter().map(|byte| format!("{byte:02x}")).collect())
    }
}
