//! Seal comparison summaries for one public Finding without granting arm access.

use memscope_protocol::{
    BehaviorGoal, CheckOutcome, CheckResult, ComparedObservation, ExperimentArm, ExperimentCheck,
    ExperimentDetail, ExperimentPair, ExperimentRef, ExperimentReport, ExperimentReview,
    FindingExperiments, GetExperiment, Observation, ObservationEvent, RuleInputDataRef,
    VerificationOutcome,
};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use sqlx::{PgConnection, Postgres, Transaction, postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use super::{
    Arm, ArmVerification, CaptureEndGap, CaptureReportIssue, CheckEvidence, CheckPlan,
    ExperimentAdministration, ExperimentAdmission, ExperimentError, ExperimentPlan,
    ExperimentScope, evidence, journal_scope, same_scope, verification,
};
use crate::checks::{approved_reference, correlated_start, visible_rule};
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
}

impl PublishedComparison {
    /// Add the actual identity assigned at publication.
    fn report(self, id: Uuid, revision: i64) -> ExperimentReport {
        ExperimentReport {
            reference: ExperimentRef {
                id,
                revision: revision.to_string(),
            },
            goal: self.goal,
            outcome: self.outcome,
            control: self.control,
            treatment: self.treatment,
        }
    }

    /// Align the published checks by slot. Absence of an entire arm is different
    /// from a present arm with no capture gaps or a plan without a regression.
    fn review(self, reference: ExperimentRef) -> ExperimentReview {
        let split = |arm: Option<ExperimentArm>| {
            arm.map(|arm| {
                (
                    Some(arm.state),
                    Some(arm.behavior),
                    arm.regression,
                    Some(arm.capture_gaps),
                )
            })
            .unwrap_or_default()
        };
        let (state, behavior, regression, gaps) = split(self.control);
        let (new_state, new_behavior, new_regression, new_gaps) = split(self.treatment);
        ExperimentReview {
            reference,
            goal: self.goal,
            outcome: self.outcome,
            state: ExperimentPair {
                control: state,
                treatment: new_state,
            },
            behavior: ExperimentPair {
                control: behavior,
                treatment: new_behavior,
            },
            regression: (self.goal == BehaviorGoal::Recovery).then_some(ExperimentPair {
                control: regression,
                treatment: new_regression,
            }),
            capture_gaps: ExperimentPair {
                control: gaps,
                treatment: new_gaps,
            },
        }
    }
}

impl ExperimentAdministration {
    /// Admit a comparison for the selected exact public Finding before dispatch.
    /// The owner connection names the origin Journal. No observation or check
    /// is copied, and each arm requires its own independently approved inputs.
    /// # Errors
    /// Rejects missing or superseded Findings, incompatible approved rules,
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
        let slot = match subject_kind.as_str() {
            "state_observed" => &plan.control.state,
            "task_result" => &plan.control.behavior,
            _ => {
                return Err(ExperimentError::Invalid(
                    "the Finding does not use a supported comparison subject",
                ));
            }
        };
        verify_origin_workload(&mut tx, &result, &subject_kind, &plan).await?;
        let input = result.input.as_ref().ok_or(ExperimentError::NotFound)?;
        let data_id = sqlx::query_scalar(
            "SELECT data_id FROM rule_inputs
             WHERE input_id = $1 AND revision::text = $2 AND rule_id = $3
               AND source_id = $4 AND event_id = $5",
        )
        .bind(&input.id)
        .bind(&input.revision)
        .bind(&result.rule.id)
        .bind(&result.subject.source_id)
        .bind(&result.subject.event_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(ExperimentError::NotFound)?;
        let original_input = approved_reference(
            &mut tx,
            &result.rule,
            &RuleInputDataRef {
                id: data_id,
                revision: "1".into(),
            },
            false,
        )
        .await?;
        tx.commit().await?;
        let mut control = arm_read(&self.control).await?;
        let same_rule: bool = sqlx::query_scalar(
            "SELECT EXISTS (
                 SELECT 1 FROM rule_bindings WHERE rule_id = $1 AND revision::text = $2
                   AND rule_name = $3 AND source_digest = $4
             )",
        )
        .bind(&slot.rule.id)
        .bind(&slot.rule.revision)
        .bind(&result.rule_name)
        .bind(digest)
        .fetch_one(&mut *control)
        .await?;
        if !same_rule {
            return Err(ExperimentError::Invalid(
                "the comparison does not test the Finding's approved rule",
            ));
        }
        let comparison_input =
            approved_reference(&mut control, &slot.rule, &slot.reference, false).await?;
        if original_input.texts != comparison_input.texts {
            return Err(ExperimentError::Invalid(
                "the Finding and comparison require different independent facts",
            ));
        }
        control.commit().await?;
        self.admit_in_scope(
            plan,
            ExperimentScope::Finding {
                journal_id,
                finding_id: id.to_owned(),
                revision: revision.to_owned(),
                check_id: result.check_id,
            },
        )
        .await
    }

    /// Seal the actual independently bound results in the original Finding Journal.
    /// Only a Finding-scoped admission and the exact approved arm Journals can
    /// publish. Arm references identify evidence inside the retained summary
    /// without granting access to an arm or its independent inputs.
    /// # Errors
    /// Rejects held results, mismatched or stale authorities, an empty
    /// comparison, and conflicting or withdrawn publication retries.
    pub async fn publish(
        &self,
        origin: &str,
        id: Uuid,
    ) -> Result<ExperimentReport, ExperimentError> {
        let mut control = arm_read(&self.control).await?;
        let report = verification(&mut control, id).await?;
        let ExperimentScope::Finding {
            journal_id,
            finding_id,
            revision,
            check_id,
        } = &report.admission.scope
        else {
            return Err(ExperimentError::NotFound);
        };
        if report.control.is_none() && report.treatment.is_none() {
            return Err(ExperimentError::Invalid("no verified arm was retained"));
        }

        let mut treatment = arm_read(&self.treatment).await?;
        let published = PublishedComparison {
            goal: report.admission.plan.behavior_goal,
            outcome: report.outcome,
            control: visible_arm(
                &mut control,
                &report.admission,
                Arm::Control,
                report.control.as_ref(),
            )
            .await?,
            treatment: visible_arm(
                &mut treatment,
                &report.admission,
                Arm::Treatment,
                report.treatment.as_ref(),
            )
            .await?,
        };
        control.commit().await?;
        treatment.commit().await?;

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
        verify_origin_workload(&mut tx, &original, &kind, &report.admission.plan).await?;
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
        tx.commit().await?;
        Ok(saved.report(id, saved_revision))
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
    /// Read one exact publication, even when it has left the bounded history page.
    /// Resolve visibility and current applicability in one statement. A historical
    /// Finding can retain its comparison after its rule is revoked.
    ///
    /// # Errors
    /// Rejects an invalid grant. Missing, private, mismatched and withdrawn
    /// publications share the same not-found response.
    pub async fn experiment(
        &self,
        token: &str,
        request: GetExperiment,
    ) -> Result<ExperimentDetail, Error> {
        self.authorize_read(token)?;
        let GetExperiment {
            finding,
            experiment,
        } = request;
        let parent = decimal_revision(&finding.revision).ok_or(Error::NotFound)?;
        let revision = decimal_revision(&experiment.revision).ok_or(Error::NotFound)?;
        let (finding_current, Json(report)) =
            sqlx::query_as::<_, (bool, Json<PublishedComparison>)>(
                "SELECT f.current, e.report FROM public_finding_revisions f
                 JOIN finding_experiments e ON e.finding_revision = f.revision
                 WHERE f.finding_id = $1 AND f.revision = $2
                   AND e.experiment_id = $3 AND e.revision = $4 AND e.withdrawn_at IS NULL",
            )
            .bind(&finding.id)
            .bind(parent)
            .bind(experiment.id)
            .bind(revision)
            .fetch_optional(&self.pool)
            .await?
            .ok_or(Error::NotFound)?;
        Ok(ExperimentDetail {
            finding,
            finding_current,
            isolated_experiment: report.review(experiment),
        })
    }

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
        let rows =
            sqlx::query_as::<_, (Option<Uuid>, Option<i64>, Option<Json<PublishedComparison>>)>(
                "SELECT e.experiment_id, e.revision, e.report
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
            .filter_map(|(id, revision, report)| Some(report?.0.report(id?, revision?)))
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

/// Resolve an explicitly authorized applicable public Finding with its rule.
async fn current_finding(
    tx: &mut PgConnection,
    id: &str,
    revision: i64,
) -> Result<(Uuid, CheckResult, String, Vec<u8>), ExperimentError> {
    // Corrections and revocations take this same binding lock. Read the
    // current revision in a new statement after any competing edit commits.
    let rule_id: String = sqlx::query_scalar(
        "SELECT b.rule_id FROM finding_revisions f
         JOIN check_attempts a ON a.attempt_id = f.check_id
         JOIN check_registrations r USING (registration_id)
         JOIN rule_bindings b USING (rule_id)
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
            "SELECT c.identity, f.result, b.subject_kind, b.source_digest
             FROM public_finding_revisions f
             JOIN rule_bindings b ON b.rule_id = f.result #>> '{rule,id}'
             CROSS JOIN journal_cursor c
             WHERE f.finding_id = $1 AND f.revision = $2 AND b.rule_id = $3
               AND f.current AND c.singleton",
        )
        .bind(id)
        .bind(revision)
        .bind(rule_id)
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
/// Rule text alone does not identify which task, history or state was observed.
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
    evidence::validate_rules(tx, plan, scope, false).await?;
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

/// Project the original public rule and confirmed subject without copying arm bodies.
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
    let (rule_name, explanation) = visible_rule(tx, &plan.rule).await?;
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
        rule: plan.rule.clone(),
        rule_name,
        explanation,
        observed,
        through: current.through,
        expected,
        actual: current.outcome,
        gaps: current.gaps,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use memscope_protocol::{RuleExplanation, RuleRef, TaskOutcome};

    #[test]
    fn a_missing_control_preserves_treatment_evidence_and_the_recovery_slot() {
        let check = |id: &str, observed, actual| ExperimentCheck {
            check_id: id.into(),
            rule: RuleRef {
                id: id.into(),
                revision: "1".into(),
            },
            rule_name: id.into(),
            explanation: RuleExplanation {
                declaration: id.into(),
                criteria: vec![],
            },
            observed,
            through: "17".to_owned().try_into().unwrap(),
            expected: CheckOutcome::Satisfied,
            actual,
            gaps: vec![],
        };
        let task = || ComparedObservation::TaskResult {
            outcome: TaskOutcome::Completed,
        };
        let report = PublishedComparison {
            goal: BehaviorGoal::Recovery,
            outcome: VerificationOutcome::Inconclusive,
            control: None,
            treatment: Some(ExperimentArm {
                state: check(
                    "state",
                    ComparedObservation::MemorySnapshot { memories: 1 },
                    CheckOutcome::Satisfied,
                ),
                behavior: check("original", task(), CheckOutcome::Violated),
                regression: Some(check("normal", task(), CheckOutcome::Satisfied)),
                capture_gaps: vec![],
            }),
        };
        let review = report.review(ExperimentRef {
            id: Uuid::new_v4(),
            revision: "3".into(),
        });
        assert_eq!(review.outcome, VerificationOutcome::Inconclusive);
        assert_eq!(review.capture_gaps.control, None);
        assert_eq!(review.capture_gaps.treatment, Some(vec![]));
        assert!(review.state.control.is_none() && review.behavior.control.is_none());
        assert_eq!(
            review.state.treatment.unwrap().actual,
            CheckOutcome::Satisfied
        );
        assert_eq!(
            review.behavior.treatment.unwrap().actual,
            CheckOutcome::Violated
        );
        let normal = review.regression.unwrap();
        assert_eq!(normal.control, None);
        assert_eq!(normal.treatment.unwrap().check_id, "normal");
    }
}
