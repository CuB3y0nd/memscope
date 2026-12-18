//! Seal comparison summaries for one public Finding without granting arm access.

use memscope_protocol::check::{CheckInputDataRef, CheckOutcome, CheckResult};
use memscope_protocol::experiment::{
    BehaviorGoal, ComparedObservation, DemoRepairApproval, ExperimentArm, ExperimentCheck,
    ExperimentRef, ExperimentReport, FindingExperiments, RecoveryEvidence, VerificationOutcome,
};
use memscope_protocol::observation::{Observation, ObservationEvent};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use sqlx::{PgConnection, Postgres, Transaction, postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use super::{
    Arm, ArmVerification, CaptureEndGap, CaptureReportIssue, CheckEvidence, CheckPlan,
    ExperimentAdministration, ExperimentAdmission, ExperimentError, ExperimentPlan,
    ExperimentScope, evidence, journal_scope, mutation, recovery, same_scope, verification,
};
use crate::checks::{approved_reference, correlated_start};
use crate::{Error, Journal};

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
        demo_approval: Option<DemoRepairApproval>,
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
            demo_approval,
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
    ) -> Result<ExperimentAdmission, ExperimentError> {
        let version = decimal_revision(revision).ok_or(ExperimentError::NotFound)?;
        let pool = PgPoolOptions::new()
            .max_connections(1)
            .connect(origin)
            .await?;
        let mut tx = pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            .execute(&mut *tx)
            .await?;
        let (journal_id, result, subject_kind, digest) =
            current_finding(&mut tx, id, version).await?;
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
                let (_, readback) = mutation::origin(&mut tx, &result, &plan, None).await?;
                tx.commit().await?;
                return self.admit_in_scope(plan, scope(Some(readback))).await;
            }
            _ => {
                return Err(ExperimentError::Invalid(
                    "the Finding does not use a supported comparison subject",
                ));
            }
        };
        verify_origin_workload(&mut tx, &result, &subject_kind, &plan).await?;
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
        let mut control = arm_read(&self.control).await?;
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
        self.admit_in_scope(plan, scope(None)).await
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
        let mut control = arm_read(&self.control).await?;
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

        let mut treatment = arm_read(&self.treatment).await?;
        let mut published = PublishedComparison {
            goal: report.admission.plan.behavior_goal,
            outcome: report.outcome,
            control: visible_arm(
                &mut control,
                &report.admission,
                Arm::Control,
                report.control.as_ref(),
            )
            .await?,
            recovery: None,
            treatment: visible_arm(
                &mut treatment,
                &report.admission,
                Arm::Treatment,
                report.treatment.as_ref(),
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
        let version = decimal_revision(revision).ok_or(ExperimentError::NotFound)?;
        let (origin_id, original, kind, _) = current_finding(&mut tx, finding_id, version).await?;
        if origin_id != *journal_id || original.check_id != *check_id {
            return Err(ExperimentError::NotFound);
        }
        let mut candidate = None;
        if kind == "mutation" {
            let (Some(before), Some(after), VerificationOutcome::Passed) =
                (&report.control, &report.treatment, report.outcome)
            else {
                return Err(ExperimentError::Invalid(
                    "a write recovery requires decisive passing control, correction, and regression checks",
                ));
            };
            let readback = baseline_readback
                .as_ref()
                .ok_or(ExperimentError::NotFound)?;
            let (write, _) =
                mutation::origin(&mut tx, &original, &report.admission.plan, Some(readback))
                    .await?;
            let replacement = mutation::verify_comparison(
                (&mut control, &report.admission.control, before),
                (&mut treatment, &report.admission.treatment, after),
                &write,
            )
            .await?;
            if let Some(pointer) = recovery_task_text {
                published.recovery = Some(
                    recovery::public_evidence(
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
                        &replacement,
                        pointer,
                    )
                    .await?,
                );
                let contract = super::recheck::RecheckContract::seal(
                    &mut treatment,
                    origin_id,
                    &report.admission,
                    after,
                    &write.native_id,
                    &replacement,
                )
                .await?;
                candidate = Some((write.native_id, contract));
            }
        } else {
            if recovery_task_text.is_some() {
                return Err(ExperimentError::Invalid(
                    "only a verified native write recovery can publish comparison text",
                ));
            }
            verify_origin_workload(&mut tx, &original, &kind, &report.admission.plan).await?;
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
        if let Some((native_id, contract)) = candidate {
            let plan = &report.admission.plan;
            sqlx::query(
                "INSERT INTO repair_candidates
                    (comparison_revision, baseline_sha256, comparison_sha256, native_scope, native_id, image_sha256, recheck_contract)
                 VALUES ($1, $2, $3, $4, $5, $6, $7) ON CONFLICT (comparison_revision) DO NOTHING",
            )
            .bind(saved_revision)
            .bind(&plan.baseline_sha256)
            .bind(&plan.comparison_sha256)
            .bind(&plan.control.native_scope)
            .bind(native_id)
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
        let version = decimal_revision(revision).ok_or(ExperimentError::NotFound)?;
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
        let version = decimal_revision(revision).ok_or(Error::NotFound)?;
        type ReportRow = (
            Option<Uuid>,
            Option<i64>,
            Option<Json<PublishedComparison>>,
            Option<Json<DemoRepairApproval>>,
        );
        let rows = sqlx::query_as::<_, ReportRow>(
            "SELECT e.experiment_id, e.revision, e.report,
                   demo_repair_approval(e.revision, f.current)
             FROM public_finding_revisions f
             LEFT JOIN LATERAL (
                 SELECT experiment_id, revision, report FROM finding_experiments
                 WHERE finding_revision = f.revision AND withdrawn_at IS NULL
                 ORDER BY revision DESC LIMIT $3
             ) e ON true
             WHERE f.finding_id = $1 AND f.revision = $2
             ORDER BY e.revision DESC",
        )
        .bind(id)
        .bind(version)
        .bind(REPORT_LIMIT as i64 + 1)
        .fetch_all(&self.pool)
        .await?;
        if rows.is_empty() {
            return Err(Error::NotFound);
        }
        let truncated = rows.len() > REPORT_LIMIT;
        let experiments = rows
            .into_iter()
            .take(REPORT_LIMIT)
            .filter_map(|(id, revision, report, approval)| {
                Some(
                    report?
                        .0
                        .report(id?, revision?, approval.map(|Json(value)| value)),
                )
            })
            .collect();
        Ok(FindingExperiments {
            experiments,
            truncated,
        })
    }
}

/// Retain the same read snapshot for each isolated arm's metadata and checks.
async fn arm_read(pool: &sqlx::PgPool) -> Result<Transaction<'_, Postgres>, ExperimentError> {
    let mut tx = pool.begin().await?;
    sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        .execute(&mut *tx)
        .await?;
    Ok(tx)
}

/// Resolve an explicitly authorized applicable public Finding with its check.
pub(crate) async fn current_finding(
    tx: &mut PgConnection,
    id: &str,
    revision: i64,
) -> Result<(Uuid, CheckResult, String, Vec<u8>), ExperimentError> {
    // Corrections and revocations take this same binding lock. Read the
    // current revision in a new statement after any competing edit commits.
    let approval_id: String = sqlx::query_scalar(
        "SELECT b.approval_id FROM finding_revisions f
         JOIN check_attempts a ON a.attempt_id = f.check_id
         JOIN check_registrations r USING (registration_id)
         JOIN check_bindings b USING (approval_id)
         WHERE f.finding_id = $1 AND f.revision = $2 AND NOT b.private
         FOR SHARE OF b",
    )
    .bind(id)
    .bind(revision)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::NotFound)?;
    let (journal, Json(result), kind, digest) =
        sqlx::query_as::<_, (Uuid, Json<CheckResult>, String, Vec<u8>)>(
            "SELECT c.identity, f.result, b.subject_kind, b.definition_digest
             FROM public_finding_revisions f
             JOIN check_bindings b ON b.approval_id = f.result #>> '{check,id}'
             CROSS JOIN journal_cursor c
             WHERE f.finding_id = $1 AND f.revision = $2 AND b.approval_id = $3
               AND f.current AND c.singleton",
        )
        .bind(id)
        .bind(revision)
        .bind(approval_id)
        .fetch_optional(tx)
        .await?
        .ok_or(ExperimentError::NotFound)?;
    Ok((journal, result, kind, digest))
}

/// The same positive decimal identity the Finding API opens.
fn decimal_revision(raw: &str) -> Option<i64> {
    raw.parse::<i64>()
        .ok()
        .filter(|value| *value > 0 && value.to_string() == raw)
}

/// Bind the real origin task and its native scope at the Finding's knowledge cut.
/// Check text alone does not identify which task, history or state was observed.
async fn verify_origin_workload(
    tx: &mut PgConnection,
    result: &CheckResult,
    kind: &str,
    plan: &ExperimentPlan,
) -> Result<(), ExperimentError> {
    let actual = if kind == "state_observed" {
        sqlx::query_scalar::<_, Json<Map<String, Value>>>(
            "SELECT CASE WHEN (entry.observation #>> '{payload,input,text}') IS JSON OBJECT WITH UNIQUE KEYS
                         THEN (entry.observation #>> '{payload,input,text}')::jsonb END
             FROM journal_events anchor
             JOIN journal_events entry
               ON entry.source_id = anchor.observation #>> '{payload,snapshot,through_event,source_id}'
              AND entry.event_id = anchor.observation #>> '{payload,snapshot,through_event,event_id}'
             JOIN journal_sources source ON source.source_id = entry.source_id
             WHERE anchor.source_id = $1 AND anchor.event_id = $2 AND anchor.position <= $3
               AND anchor.observation #>> '{payload,kind}' = 'state_observed'
               AND anchor.observation #>> '{payload,snapshot,native_scope}' = $4
               AND jsonb_typeof(anchor.observation #> '{payload,members}') = 'array'
               AND entry.position < anchor.position
               AND entry.position::text = anchor.observation #>> '{payload,snapshot,through}'
               AND source.kind = 'execution' AND entry.observation #>> '{payload,kind}' = 'task_started'
               AND entry.observation #>> '{payload,input,status}' = 'available'
               AND (entry.observation #>> '{payload,input,text}') IS JSON OBJECT WITH UNIQUE KEYS",
        )
        .bind(&result.subject.source_id)
        .bind(&result.subject.event_id)
        .bind(result.through.get())
        .bind(&plan.control.native_scope)
        .fetch_optional(&mut *tx)
        .await?
        .map(|input| input.0)
    } else {
        let Some(entry) =
            correlated_start(tx, &result.subject, 0, result.through.get(), false).await?
        else {
            return Err(ExperimentError::Invalid(
                "the Finding lacks a verified original task",
            ));
        };
        let scope_matches: bool = sqlx::query_scalar(
            "SELECT EXISTS (
                 SELECT 1 FROM journal_events anchor
                 JOIN journal_sources source USING (source_id)
                 WHERE source.kind = 'backend'
                   AND anchor.observation #>> '{payload,kind}' = 'state_observed'
                   AND anchor.observation #>> '{payload,snapshot,native_scope}' = $1
                   AND jsonb_typeof(anchor.observation #> '{payload,members}') = 'array'
                   AND anchor.observation #>> '{payload,snapshot,through_event,source_id}' = $2
                   AND anchor.observation #>> '{payload,snapshot,through_event,event_id}' = $3
                   AND anchor.observation #>> '{payload,snapshot,through}' = $4
                   AND anchor.position > $5 AND anchor.position <= $6
             )",
        )
        .bind(&plan.control.native_scope)
        .bind(&result.subject.source_id)
        .bind(&entry.event_id)
        .bind(entry.position.to_string())
        .bind(entry.position)
        .bind(result.through.get())
        .fetch_one(&mut *tx)
        .await?;
        scope_matches.then_some(entry.input.0)
    };
    if actual.as_ref().is_none_or(|input| {
        evidence::task_content(input) != evidence::task_content(&plan.control.task)
    }) {
        return Err(ExperimentError::Invalid(
            "the comparison does not match the Finding's original task and native scope",
        ));
    }
    Ok(())
}

/// Project only checked, still authorized evidence in the exact admitted arm.
async fn visible_arm(
    tx: &mut Transaction<'_, Postgres>,
    admission: &ExperimentAdmission,
    arm: Arm,
    retained: Option<&ArmVerification>,
) -> Result<Option<ExperimentArm>, ExperimentError> {
    let (plan, scope) = arm.select(admission);
    if !same_scope(scope, &journal_scope(tx).await?) {
        return Err(ExperimentError::NotFound);
    }
    evidence::validate_checks(tx, plan, scope, false).await?;
    let Some(retained) = retained else {
        return Ok(None);
    };
    let expected_state = if matches!(arm, Arm::Control) {
        CheckOutcome::Violated
    } else {
        CheckOutcome::Satisfied
    };
    let expected_behavior = match (arm, admission.plan.behavior_goal) {
        (Arm::Control, BehaviorGoal::Recovery) => CheckOutcome::Violated,
        _ => CheckOutcome::Satisfied,
    };
    let state = visible_check(
        tx,
        &plan.state,
        &scope.backend_source,
        scope,
        &retained.state,
        expected_state,
    )
    .await?;
    let behavior = visible_check(
        tx,
        &plan.behavior,
        &scope.execution_source,
        scope,
        &retained.behavior,
        expected_behavior,
    )
    .await?;
    let regression = match (&plan.regression, &retained.regression) {
        (Some(normal), Some(observed)) => Some(
            visible_check(
                tx,
                &normal.behavior,
                &scope.execution_source,
                scope,
                &observed.behavior,
                CheckOutcome::Satisfied,
            )
            .await?,
        ),
        (None, None) => None,
        _ => return Err(ExperimentError::NotFound),
    };
    let missing_report = retained
        .capture
        .report_issues
        .contains(&CaptureReportIssue::MissingFrame);
    let capture_gaps = retained
        .capture
        .report_issues
        .iter()
        .map(|issue| match issue {
            CaptureReportIssue::MissingFrame => {
                "The run did not confirm that recording had finished.".to_owned()
            }
            CaptureReportIssue::InvalidFrame => {
                "The capture completion report was invalid.".to_owned()
            }
            CaptureReportIssue::UnregisteredSource => {
                "A capture report named an unregistered source.".to_owned()
            }
        })
        .chain(
            ["Memory backend", "Agent execution"]
                .into_iter()
                .zip(&retained.capture.sources)
                .flat_map(|(role, source)| {
                    source
                        .gaps
                        .iter()
                        .filter(move |gap| !missing_report || **gap != CaptureEndGap::MissingReport)
                        .map(move |gap| format!("{role}: {}", capture_gap(*gap)))
                }),
        )
        .collect();
    Ok(Some(ExperimentArm {
        state,
        behavior,
        regression,
        capture_gaps,
    }))
}

/// Human-readable capture limits without the private stream identifiers.
fn capture_gap(gap: CaptureEndGap) -> &'static str {
    match gap {
        CaptureEndGap::MissingReport => "no completion report arrived.",
        CaptureEndGap::UnavailableReport => "the final report was unavailable.",
        CaptureEndGap::IncompleteReport => "the report did not establish settled capture.",
        CaptureEndGap::StreamMismatch => "the recorded stream did not match this run.",
        CaptureEndGap::SequenceGap => "recorded observations and reports did not reconcile.",
        CaptureEndGap::IncompleteContent => "captured content was incomplete.",
    }
}

/// Project the original public check and confirmed subject without copying arm bodies.
async fn visible_check(
    tx: &mut PgConnection,
    plan: &CheckPlan,
    source: &str,
    scope: &super::JournalAdmission,
    retained: &CheckEvidence,
    expected: CheckOutcome,
) -> Result<ExperimentCheck, ExperimentError> {
    let current = evidence::check(tx, plan, source, &retained.check_id, scope).await?;
    if current != *retained {
        return Err(ExperimentError::NotFound);
    }
    let (check_name, explanation) = crate::checks::visible_check(tx, &plan.check).await?;
    let (_, value) = evidence::observation(tx, &current.subject, &current, scope).await?;
    let observation: Observation = serde_json::from_value(value)?;
    let observed = match observation.payload {
        ObservationEvent::StateObserved {
            members: Some(members),
            ..
        } => ComparedObservation::MemorySnapshot {
            memories: members.len(),
        },
        ObservationEvent::TaskResult { outcome, .. } => ComparedObservation::TaskResult { outcome },
        _ => return Err(ExperimentError::NotFound),
    };
    Ok(ExperimentCheck {
        check_id: current.check_id,
        check: plan.check.clone(),
        check_name,
        explanation,
        observed,
        through: current.through,
        expected,
        actual: current.outcome,
        gaps: current.gaps,
    })
}
