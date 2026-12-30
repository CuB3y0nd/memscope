//! Seal comparison summaries for one public Finding without granting arm access.

mod arm;
pub(super) mod origin;

use memscope_protocol::check::{CheckInputDataRef, CheckResult};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::{
    AnswerTrace, BehaviorGoal, ExperimentArm, ExperimentRef, ExperimentReport, FindingExperiments,
    NativeReplacement, RecoveryChange, RecoveryEvidence, RepairApproval, RepairOffer,
    VerificationOutcome,
};
use serde::{Deserialize, Serialize};
use sqlx::{postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use super::{
    Arm, ExperimentAdministration, ExperimentAdmission, ExperimentError, ExperimentPlan,
    ExperimentScope, mutation, recovery, verification,
};
use crate::checks::approved_reference;
use crate::findings::parse_revision;
use crate::{Error, Journal};
use memscope_protocol::finding::{FindingRef, InvestigationStop};
use memscope_protocol::investigation::evidence::PublishedResult;
use memscope_protocol::investigation::proposal::RelatedEdit;

/// Bound the comparison history returned with one Finding revision.
const REPORT_LIMIT: usize = 8;

/// Durable result fields exposed under the explicitly approved publication.
/// The primary Journal assigns a separate stable revision to this record.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
struct PublishedComparison {
    goal: BehaviorGoal,
    outcome: VerificationOutcome,
    control: Option<ExperimentArm>,
    treatment: Option<ExperimentArm>,
    #[serde(skip_serializing_if = "Option::is_none")]
    recovery: Option<RecoveryEvidence>,
}

impl PublishedComparison {
    /// Add the actual identity assigned at publication.
    fn report(
        self,
        id: Uuid,
        revision: i64,
        repair_approval: Option<RepairApproval>,
    ) -> ExperimentReport {
        ExperimentReport {
            reference: ExperimentRef {
                id,
                revision: revision.to_string(),
            },
            goal: self.goal,
            outcome: self.outcome,
            control: self.control,
            treatment: self.treatment,
            recovery: self.recovery,
            repair_offer: None,
            repair_approval,
        }
    }
}

/// Independently reviewed writes retained in proposal order.
struct WriteSet {
    anchor: mutation::OriginWrite,
    primary: bool,
    originals: Vec<mutation::OriginWrite>,
    related: Vec<RelatedEdit>,
}

impl WriteSet {
    async fn resolve(
        tx: &mut sqlx::PgConnection,
        admission: &ExperimentAdmission,
        owner: Uuid,
        version: i64,
        anchor: &CheckResult,
        readback: &EventRef,
    ) -> Result<Self, ExperimentError> {
        let (original, _) = mutation::origin(tx, anchor, &admission.plan, Some(readback)).await?;
        let proposal = super::trial::verified_proposal(tx, version, admission.plan.id).await?;
        let primary = proposal
            .as_ref()
            .is_none_or(|value| value.replacement.is_some());
        let related = proposal.map_or_else(Vec::new, |value| value.related_edits);
        let mut originals = if primary {
            vec![original.clone()]
        } else {
            Vec::new()
        };
        for edit in &related {
            let revision = parse_revision(&edit.finding.revision)?;
            let (journal, result, kind, _) =
                origin::current_finding(tx, &edit.finding.id, revision).await?;
            if journal != owner
                || kind != "mutation"
                || result.subject != edit.subject
                || anchor.subject.source_id != result.subject.source_id
                || !result.gaps.is_empty()
            {
                return Err(ExperimentError::Invalid(
                    "a related repair lost its independent evidence",
                ));
            }
            let (write, _) = mutation::origin(tx, &result, &admission.plan, None).await?;
            if originals
                .iter()
                .any(|prior| prior.native_id == write.native_id)
            {
                return Err(ExperimentError::Invalid("repair targets must be distinct"));
            }
            originals.push(write);
        }
        Ok(Self {
            anchor: original,
            primary,
            originals,
            related,
        })
    }

    fn native(&self, replacements: &[String]) -> Result<Vec<NativeReplacement>, ExperimentError> {
        if self.originals.len() != replacements.len()
            || !self
                .related
                .iter()
                .zip(&replacements[usize::from(self.primary)..])
                .all(|(edit, body)| &edit.replacement == body)
        {
            return Err(ExperimentError::Invalid(
                "the observed edit set differs from the reviewed proposal",
            ));
        }
        Ok(self
            .originals
            .iter()
            .zip(replacements)
            .map(|(write, body)| NativeReplacement {
                native_id: write.native_id.clone(),
                original_memory: write.body.clone(),
                replacement_memory: body.clone(),
            })
            .collect())
    }

    fn show_related(
        &self,
        evidence: &mut RecoveryEvidence,
        changes: &[NativeReplacement],
    ) -> Result<(), ExperimentError> {
        evidence.related_changes = self
            .related
            .iter()
            .zip(&changes[usize::from(self.primary)..])
            .map(|(edit, change)| {
                Ok(RecoveryChange {
                    subject: edit.subject.clone(),
                    original_memory: recovery::publishable_text(Some(&change.original_memory))?
                        .into(),
                    replacement_memory: recovery::publishable_text(Some(
                        &change.replacement_memory,
                    ))?
                    .into(),
                })
            })
            .collect::<Result<_, ExperimentError>>()?;
        Ok(())
    }

    fn displayed_anchor<'a>(&'a self, replacements: &'a [String]) -> &'a str {
        if self.primary {
            &replacements[0]
        } else {
            &self.anchor.body
        }
    }
}

impl ExperimentAdministration {
    /// Admit a comparison for the selected exact public Finding before dispatch.
    /// The owner connection names the origin Journal. No observation or check
    /// is copied, and each arm requires its own independently approved inputs.
    /// # Errors
    /// Rejects missing or superseded Findings, incompatible approved checks,
    /// held inputs and any origin Journal reused as an experiment arm.
    pub async fn admit_for_finding(
        &self,
        origin: &str,
        id: &str,
        revision: &str,
        plan: ExperimentPlan,
        task_pointer: Option<&str>,
    ) -> Result<ExperimentAdmission, ExperimentError> {
        let version = parse_revision(revision).map_err(|_| ExperimentError::NotFound)?;
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(origin)
            .await?;
        let mut tx = pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            .execute(&mut *tx)
            .await?;
        let (journal_id, result, subject_kind, digest) =
            origin::current_finding(&mut tx, id, version).await?;
        if !result.gaps.is_empty() {
            return Err(ExperimentError::Invalid(
                "the Finding has unresolved evidence",
            ));
        }
        let scope = |baseline_readback| ExperimentScope::Finding {
            journal_id,
            finding_id: id.to_owned(),
            revision: revision.to_owned(),
            check_id: result.check_id.clone(),
            baseline_readback,
        };
        let slot = match subject_kind.as_str() {
            "state_observed" => &plan.control.state,
            "task_result" => &plan.control.behavior,
            "mutation" => {
                let (write, readback) = mutation::origin(&mut tx, &result, &plan, None).await?;
                let admission = self
                    .admit_in_scope(
                        plan,
                        scope(Some(readback)),
                        Some((&mut tx, version, task_pointer, &write)),
                    )
                    .await?;
                tx.commit().await?;
                return Ok(admission);
            }
            _ => {
                return Err(ExperimentError::Invalid(
                    "the Finding does not use a supported comparison subject",
                ));
            }
        };
        origin::verify_workload(&mut tx, &result, &subject_kind, &plan).await?;
        let input = result.input.as_ref().ok_or(ExperimentError::NotFound)?;
        let data_id = sqlx::query_scalar(
            "SELECT data_id FROM check_inputs
             WHERE input_id = $1 AND revision::text = $2 AND approval_id = $3
               AND source_id = $4 AND event_id = $5",
        )
        .bind(&input.id)
        .bind(&input.revision)
        .bind(&result.check.id)
        .bind(&result.subject.source_id)
        .bind(&result.subject.event_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(ExperimentError::NotFound)?;
        let original_input = approved_reference(
            &mut tx,
            &result.check,
            &CheckInputDataRef {
                id: data_id,
                revision: "1".into(),
            },
            false,
        )
        .await?;
        tx.commit().await?;
        let mut control = arm::read(&self.control).await?;
        let same_definition: bool = sqlx::query_scalar(
            "SELECT EXISTS (
                 SELECT 1 FROM check_bindings WHERE approval_id = $1 AND revision::text = $2
                   AND check_name = $3 AND definition_digest = $4
             )",
        )
        .bind(&slot.check.id)
        .bind(&slot.check.revision)
        .bind(&result.check_name)
        .bind(digest)
        .fetch_one(&mut *control)
        .await?;
        if !same_definition {
            return Err(ExperimentError::Invalid(
                "the comparison does not test the Finding's approved check",
            ));
        }
        let comparison_input =
            approved_reference(&mut control, &slot.check, &slot.reference, false).await?;
        if original_input.texts != comparison_input.texts {
            return Err(ExperimentError::Invalid(
                "the Finding and comparison require different independent facts",
            ));
        }
        control.commit().await?;
        self.admit_in_scope(plan, scope(None), None).await
    }

    /// Record verified stops on a reviewed public recovery. Passing answer
    /// checks still require comparable normal-task use of the edited record.
    /// An explicit input release includes only the affected task's verified memories.
    ///
    /// # Errors
    /// Rejects a missing arm, unrelated owner, private comparison, or stale grant.
    pub async fn report_stops(
        &self,
        origin: &str,
        id: Uuid,
        release_task_text: Option<&str>,
        release_affected_inputs: bool,
    ) -> Result<Vec<InvestigationStop>, ExperimentError> {
        if release_affected_inputs && release_task_text.is_none() {
            return Err(ExperimentError::Invalid(
                "releasing model input requires an approved task and answer release",
            ));
        }
        let mut control = arm::read(&self.control).await?;
        let report = verification(&mut control, id).await?;
        let ExperimentScope::Finding {
            journal_id,
            finding_id,
            revision,
            check_id,
            baseline_readback: Some(readback),
        } = &report.admission.scope
        else {
            return Err(ExperimentError::NotFound);
        };
        let (Some(before), Some(after)) = (&report.control, &report.treatment) else {
            return Err(ExperimentError::NotFound);
        };
        let mut reasons = super::recovery_stops(Some(before), Some(after));
        let mut treatment = arm::read(&self.treatment).await?;
        arm::project(
            &mut control,
            &report.admission,
            Arm::Control,
            Some(before),
            report.outcome,
        )
        .await?;
        arm::project(
            &mut treatment,
            &report.admission,
            Arm::Treatment,
            Some(after),
            report.outcome,
        )
        .await?;
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(origin)
            .await?;
        let mut tx = pool.begin().await?;
        let version = parse_revision(revision)?;
        let (owner, original, _, _) = origin::current_finding(&mut tx, finding_id, version).await?;
        if owner != *journal_id || original.check_id != *check_id {
            return Err(ExperimentError::NotFound);
        }
        let writes = WriteSet::resolve(
            &mut tx,
            &report.admission,
            owner,
            version,
            &original,
            readback,
        )
        .await?;
        let write = &writes.anchor;
        let mut affected_requests = None;
        let replacements = if reasons.is_empty()
            || InvestigationStop::permits_repair_revision(&reasons)
            || reasons.contains(&InvestigationStop::ImpactNotReproduced)
        {
            match mutation::verify_comparison(
                (&mut control, &report.admission.control, before),
                (&mut treatment, &report.admission.treatment, after),
                &writes.originals,
            )
            .await
            {
                Ok(edit) => {
                    if release_affected_inputs {
                        affected_requests = Some((edit.control, edit.treatment));
                    }
                    Some(edit.replacements)
                }
                Err(ExperimentError::NormalUseUnverified) => {
                    reasons.push(InvestigationStop::NormalTaskUseUnverified);
                    None
                }
                Err(ExperimentError::Invalid(_)) => {
                    reasons.push(InvestigationStop::ComparisonUseUnverified);
                    None
                }
                Err(error) => return Err(error),
            }
        } else if release_task_text.is_some()
            && reasons.contains(&InvestigationStop::BaselineFailed)
        {
            // A failed control cannot authorize revision. Release its answer only
            // if the execution still used the exact approved edit set.
            match mutation::checkpoint_replacements(
                (&mut control, before),
                (&mut treatment, after),
                &writes.originals,
            )
            .await
            {
                Ok(replacements) => Some(replacements),
                Err(ExperimentError::Invalid(_)) => None,
                Err(error) => return Err(error),
            }
        } else {
            None
        };
        if reasons.is_empty() {
            return Ok(reasons);
        }
        let mut state_gap = None;
        if release_task_text.is_some()
            && writes.primary
            && reasons.contains(&InvestigationStop::TreatmentStateUndetermined)
            && let Some(gap) = recovery::proposed_state_gap(&mut treatment, &after.state).await?
        {
            match mutation::checkpoint_replacements(
                (&mut control, before),
                (&mut treatment, after),
                &writes.originals,
            )
            .await
            {
                Ok(replacements)
                    if gap.cites(&replacements[0]) && writes.native(&replacements).is_ok() =>
                {
                    match super::trial::verify_edit(&mut tx, version, id, &replacements[0]).await {
                        Ok(_) => state_gap = Some(gap),
                        Err(ExperimentError::Invalid(_)) => {}
                        Err(error) => return Err(error),
                    }
                }
                Ok(_) | Err(ExperimentError::Invalid(_)) => {}
                Err(error) => return Err(error),
            }
        }
        let mut evidence = None;
        let mut feedback = None;
        if let (Some(replacements), Some(pointer)) = (replacements, release_task_text) {
            let changes = writes.native(&replacements)?;
            let replacement = writes.displayed_anchor(&replacements);
            let edits = if writes.primary {
                super::trial::verify_edit(&mut tx, version, id, replacement).await?
            } else {
                Vec::new()
            };
            if writes.related.is_empty() && InvestigationStop::permits_repair_revision(&reasons) {
                feedback = match recovery::rejected_feedback(
                    recovery::RecoveryArm {
                        connection: &mut treatment,
                        scope: &report.admission.treatment,
                        verified: after,
                    },
                    &report.admission.plan.treatment,
                    replacement,
                    pointer,
                    &reasons,
                )
                .await
                {
                    Ok(mut value) => {
                        if value.affected_answer.is_some()
                            && let Some((before_request, after_request)) = &affected_requests
                        {
                            value.related_memories = recovery::companions(
                                &mut tx,
                                readback,
                                (&mut control, before_request),
                                (&mut treatment, after_request),
                                &write.native_id,
                            )
                            .await?;
                        }
                        Some(value)
                    }
                    Err(ExperimentError::Invalid(_)) => None,
                    Err(error) => return Err(error),
                };
            }
            evidence = match recovery::public_evidence(
                recovery::RecoveryArm {
                    connection: &mut control,
                    scope: &report.admission.control,
                    verified: before,
                },
                recovery::RecoveryArm {
                    connection: &mut treatment,
                    scope: &report.admission.treatment,
                    verified: after,
                },
                &write.body,
                replacement,
                pointer,
            )
            .await
            {
                Ok(mut value) => {
                    value.edits = edits;
                    writes.show_related(&mut value, &changes)?;
                    let edited: Vec<_> = changes
                        .iter()
                        .map(|change| change.native_id.as_str())
                        .collect();
                    if let Some((before_request, after_request)) = affected_requests {
                        let original = recovery::answer_input(
                            &mut control,
                            &before_request,
                            &before.behavior,
                            &edited,
                            &value.affected.original,
                        )
                        .await?;
                        let corrected = recovery::answer_input(
                            &mut treatment,
                            &after_request,
                            &after.behavior,
                            &edited,
                            &value.affected.corrected,
                        )
                        .await?;
                        if let (Some(original), Some(corrected)) = (original, corrected) {
                            value.answer_trace = Some(AnswerTrace {
                                original,
                                corrected,
                            });
                        }
                    }
                    Some(value)
                }
                Err(ExperimentError::Invalid(_)) => None,
                Err(error) => return Err(error),
            };
        }
        let revisable = feedback.is_some();
        let row = sqlx::query(
            "UPDATE finding_experiment_attempts t SET stops = $3, evidence = $4,
                    repair_feedback = CASE WHEN t.round < 3 THEN $5 END,
                    verified_arms = $6, revisable = $7 AND t.round < 3, state_gap = $8
             WHERE t.finding_revision = $1 AND t.experiment_id = $2 AND t.stops IS NULL
               AND EXISTS (SELECT FROM reserved_work w JOIN work_receipts r USING (attempt_id)
                   WHERE w.identity = $2::text AND w.purpose = 'verification'
                     AND w.round = 1 AND r.dispatched_at IS NOT NULL
                     AND r.receipt->>'outcome' = 'completed')
               AND NOT EXISTS (SELECT FROM finding_experiments WHERE experiment_id = $2)",
        )
        .bind(version)
        .bind(id)
        .bind(Json(&reasons))
        .bind(evidence.as_ref().map(Json))
        .bind(feedback.as_ref().map(Json))
        .bind(Json((before, after)))
        .bind(revisable)
        .bind(state_gap.as_ref().map(Json))
        .execute(&mut *tx)
        .await?;
        if row.rows_affected() != 1 {
            return Err(ExperimentError::Conflict);
        }
        tx.commit().await?;
        Ok(reasons)
    }

    /// Seal the actual independently bound results in the original Finding Journal.
    /// Only a Finding-scoped admission and the exact approved arm Journals can
    /// publish. Arm references identify evidence inside the retained summary
    /// without granting access to an arm or its independent inputs.
    /// An explicit task input pointer also approves the exact replacement
    /// and paired terminal texts of a fully verified native write recovery.
    /// # Errors
    /// Rejects held results, mismatched or stale authorities, an empty
    /// comparison, unqualified text publication, and conflicting retries.
    pub async fn publish(
        &self,
        origin: &str,
        id: Uuid,
        recovery_task_text: Option<&str>,
    ) -> Result<ExperimentReport, ExperimentError> {
        let mut control = arm::read(&self.control).await?;
        let report = verification(&mut control, id).await?;
        let ExperimentScope::Finding {
            journal_id,
            finding_id,
            revision,
            check_id,
            baseline_readback,
        } = &report.admission.scope
        else {
            return Err(ExperimentError::NotFound);
        };
        if report.control.is_none() && report.treatment.is_none() {
            return Err(ExperimentError::Invalid("no verified arm was retained"));
        }

        let mut treatment = arm::read(&self.treatment).await?;
        let mut published = PublishedComparison {
            goal: report.admission.plan.behavior_goal,
            outcome: report.outcome,
            control: arm::project(
                &mut control,
                &report.admission,
                Arm::Control,
                report.control.as_ref(),
                report.outcome,
            )
            .await?,
            recovery: None,
            treatment: arm::project(
                &mut treatment,
                &report.admission,
                Arm::Treatment,
                report.treatment.as_ref(),
                report.outcome,
            )
            .await?,
        };
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(origin)
            .await?;
        let mut tx = pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            .execute(&mut *tx)
            .await?;
        let version = parse_revision(revision).map_err(|_| ExperimentError::NotFound)?;
        let (origin_id, original, kind, _) =
            origin::current_finding(&mut tx, finding_id, version).await?;
        if origin_id != *journal_id || original.check_id != *check_id {
            return Err(ExperimentError::NotFound);
        }
        let mut candidate = None;
        if kind == "mutation" {
            let (Some(before), Some(after)) = (&report.control, &report.treatment) else {
                return Err(ExperimentError::Invalid(
                    "a repair requires two verified copies",
                ));
            };
            if !report.outcome.qualifies_repair() {
                return Err(ExperimentError::Invalid(
                    "the memory correction and required task checks did not qualify",
                ));
            }
            let readback = baseline_readback
                .as_ref()
                .ok_or(ExperimentError::NotFound)?;
            let writes = WriteSet::resolve(
                &mut tx,
                &report.admission,
                origin_id,
                version,
                &original,
                readback,
            )
            .await?;
            let write = &writes.anchor;
            let verified = mutation::verify_comparison(
                (&mut control, &report.admission.control, before),
                (&mut treatment, &report.admission.treatment, after),
                &writes.originals,
            )
            .await?;
            let changes = writes.native(&verified.replacements)?;
            let replacement = writes.displayed_anchor(&verified.replacements);
            let edits = if writes.primary {
                super::trial::verify_edit(&mut tx, version, report.admission.plan.id, replacement)
                    .await?
            } else {
                Vec::new()
            };
            if let Some(pointer) = recovery_task_text {
                let mut evidence = recovery::public_evidence(
                    recovery::RecoveryArm {
                        connection: &mut control,
                        scope: &report.admission.control,
                        verified: before,
                    },
                    recovery::RecoveryArm {
                        connection: &mut treatment,
                        scope: &report.admission.treatment,
                        verified: after,
                    },
                    &write.body,
                    replacement,
                    pointer,
                )
                .await?;
                evidence.edits = edits;
                writes.show_related(&mut evidence, &changes)?;
                published.recovery = Some(evidence);
                let contract = super::recheck::RecheckContract::seal(
                    &mut treatment,
                    origin_id,
                    &report.admission,
                    after,
                    &changes,
                )
                .await?;
                let related_findings = writes
                    .related
                    .into_iter()
                    .map(|edit| edit.finding)
                    .collect::<Vec<_>>();
                candidate = Some((changes, related_findings, contract));
            }
        } else {
            if recovery_task_text.is_some() {
                return Err(ExperimentError::Invalid(
                    "only a verified native write recovery can publish comparison text",
                ));
            }
            origin::verify_workload(&mut tx, &original, &kind, &report.admission.plan).await?;
        }
        control.commit().await?;
        treatment.commit().await?;
        sqlx::query(
            "INSERT INTO finding_experiments (experiment_id, finding_revision, report, approved_by)
             VALUES ($1, $2, $3, current_user) ON CONFLICT (experiment_id) DO NOTHING",
        )
        .bind(id)
        .bind(version)
        .bind(Json(&published))
        .execute(&mut *tx)
        .await?;
        let (saved_revision, finding_revision, Json(saved), withdrawn) =
            sqlx::query_as::<_, (i64, i64, Json<PublishedComparison>, bool)>(
                "SELECT revision, finding_revision, report, withdrawn_at IS NOT NULL
                 FROM finding_experiments WHERE experiment_id = $1",
            )
            .bind(id)
            .fetch_one(&mut *tx)
            .await?;
        if withdrawn || saved != published || finding_revision != version {
            return Err(ExperimentError::Conflict);
        }
        if let Some((changes, related_findings, contract)) = candidate {
            let plan = &report.admission.plan;
            sqlx::query(
                "INSERT INTO repair_candidates
                    (comparison_revision, baseline_sha256, comparison_sha256, native_scope, replacements, related_findings, image_sha256, recheck_contract)
                 VALUES ($1, $2, $3, $4, $5, $6, $7, $8) ON CONFLICT (comparison_revision) DO NOTHING",
            )
            .bind(saved_revision)
            .bind(&plan.baseline_sha256)
            .bind(&plan.comparison_sha256)
            .bind(&plan.control.native_scope)
            .bind(Json(&changes))
            .bind(Json(&related_findings))
            .bind(&plan.image_sha256)
            .bind(Json(&contract))
            .execute(&mut *tx)
            .await?;
        }
        tx.commit().await?;
        Ok(saved.report(id, saved_revision, None))
    }

    /// Withdraw exactly one comparison from Workbench without changing its result.
    /// An exact retry is safe. Only the owner of the Finding's Journal may
    /// execute this operation.
    /// # Errors
    /// A missing reference or unavailable origin Journal fails.
    pub async fn withdraw(origin: &str, id: Uuid, revision: &str) -> Result<(), ExperimentError> {
        let version = parse_revision(revision).map_err(|_| ExperimentError::NotFound)?;
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(origin)
            .await?;
        let changed = sqlx::query(
            "UPDATE finding_experiments SET withdrawn_at = COALESCE(withdrawn_at, CURRENT_TIMESTAMP)
             WHERE experiment_id = $1 AND revision = $2",
        )
        .bind(id)
        .bind(version)
        .execute(&pool)
        .await?;
        if changed.rows_affected() != 1 {
            return Err(ExperimentError::NotFound);
        }
        Ok(())
    }
}

impl Journal {
    /// Read authorized sealed results at the exact Finding revision.
    /// The same transaction snapshot resolves the public Finding and its
    /// publications. Empty is distinct from a missing or private Finding.
    /// # Errors
    /// Rejects a denied read grant or an unavailable exact Finding.
    pub async fn finding_experiments(
        &self,
        token: &str,
        id: &str,
        revision: &str,
    ) -> Result<FindingExperiments, Error> {
        self.authorize_read(token)?;
        let version = parse_revision(revision)?;
        type ReportRow = (
            Option<Uuid>,
            Option<i64>,
            Option<Json<PublishedComparison>>,
            Option<Json<RepairApproval>>,
            Option<Json<RepairOffer>>,
        );
        let rows = sqlx::query_as::<_, ReportRow>(
            "SELECT e.experiment_id, e.revision, e.report,
                   repair_approval(e.revision, f.current),
                   CASE WHEN r.target_id IS NOT NULL AND NOT EXISTS (
                       SELECT 1 FROM repair_approvals a WHERE a.comparison_revision = e.revision
                   ) THEN jsonb_build_object(
                       'target_id', r.target_id, 'target_label', r.label,
                       'declined', r.declined_at IS NOT NULL
                   ) END
             FROM public_finding_revisions f
             LEFT JOIN LATERAL (
                 SELECT experiment_id, revision, report FROM finding_experiments
                 WHERE finding_revision = f.revision AND withdrawn_at IS NULL
                 ORDER BY revision DESC LIMIT $3
             ) e ON true
             LEFT JOIN repair_targets r ON $4 AND f.current AND r.comparison_revision = e.revision AND repair_candidate_current(e.revision)
             WHERE f.finding_id = $1 AND f.revision = $2
             ORDER BY e.revision DESC",
        )
        .bind(id)
        .bind(version)
        .bind(REPORT_LIMIT as i64 + 1)
        .bind(self.allow_repair_decisions)
        .fetch_all(&self.pool)
        .await?;
        if rows.is_empty() {
            return Err(Error::NotFound);
        }
        let truncated = rows.len() > REPORT_LIMIT;
        let experiments = rows
            .into_iter()
            .take(REPORT_LIMIT)
            .filter_map(|(id, revision, report, approval, offer)| {
                let mut summary =
                    report?
                        .0
                        .report(id?, revision?, approval.map(|Json(value)| value));
                summary.repair_offer = offer.map(|Json(value)| value);
                Some(summary)
            })
            .collect();
        Ok(FindingExperiments {
            experiments,
            truncated,
        })
    }
}

impl Journal {
    /// Pin a bounded comparison index without loading any answer bodies.
    pub(crate) async fn published_results(
        &self,
        finding: &FindingRef,
    ) -> Result<(Vec<PublishedResult>, bool), Error> {
        let rows: Vec<(i64, bool)> = sqlx::query_as(
            "SELECT e.revision, e.report ? 'recovery'
             FROM public_finding_revisions f
             JOIN finding_experiments e ON e.finding_revision = f.revision
             WHERE f.finding_id = $1 AND f.revision = $2 AND f.current
               AND e.withdrawn_at IS NULL ORDER BY e.revision DESC LIMIT $3",
        )
        .bind(&finding.id)
        .bind(parse_revision(&finding.revision)?)
        .bind(REPORT_LIMIT as i64 + 1)
        .fetch_all(&self.pool)
        .await?;
        let truncated = rows.len() > REPORT_LIMIT;
        let entries = rows
            .into_iter()
            .take(REPORT_LIMIT)
            .map(|(revision, includes_text)| PublishedResult {
                revision: revision.to_string(),
                includes_text,
            })
            .collect();
        Ok((entries, truncated))
    }

    /// Recheck visibility by both exact references. No private arm connection
    /// or approval metadata is consulted by the investigation.
    pub(crate) async fn published_comparison(
        &self,
        finding: &FindingRef,
        revision: &str,
    ) -> Result<Option<ExperimentReport>, Error> {
        let version = parse_revision(revision)?;
        let row: Option<(Uuid, Json<PublishedComparison>)> = sqlx::query_as(
            "SELECT e.experiment_id, e.report
             FROM public_finding_revisions f
             JOIN finding_experiments e ON e.finding_revision = f.revision
             WHERE f.finding_id = $1 AND f.revision = $2 AND f.current
               AND e.revision = $3 AND e.withdrawn_at IS NULL",
        )
        .bind(&finding.id)
        .bind(parse_revision(&finding.revision)?)
        .bind(version)
        .fetch_optional(&self.pool)
        .await?;
        Ok(row.map(|(id, report)| report.0.report(id, version, None)))
    }
}
