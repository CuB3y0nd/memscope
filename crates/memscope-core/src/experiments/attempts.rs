//! Freeze the common workload and retain each separately admitted execution.

use memscope_protocol::experiment::RecoveryEvidence;
use memscope_protocol::finding::{FindingRef, InvestigationStop as Stop, RepairAttempt, StateGap};
use serde::Serialize;
use sqlx::{FromRow, PgConnection, postgres::PgPoolOptions, types::Json};
use uuid::Uuid;

use super::{ExperimentAdmission, ExperimentError, ExperimentPlan, fingerprint};
use crate::findings::parse_revision;
use crate::{Error, Journal};

/// Only this candidate round consumes behavioral revision feedback.
pub(crate) const REPAIR_REVISION: i16 = 3;

/// Retained identity and decisions used to authorize the next execution.
#[derive(FromRow)]
struct Previous {
    experiment_id: Uuid,
    round: i16,
    execution: i16,
    frozen: Vec<u8>,
    stops: Option<Json<Vec<Stop>>>,
    revisable: bool,
}

/// Compare the stable behavior inputs. Request IDs identify separate executions.
fn frozen_plan(
    plan: &ExperimentPlan,
    definitions: &impl Serialize,
    criteria: &[u8; 32],
) -> Result<[u8; 32], ExperimentError> {
    let normal = plan
        .control
        .regression
        .as_ref()
        .ok_or(ExperimentError::Invalid("missing the preserved task"))?;
    fingerprint(&(
        &plan.baseline_sha256,
        &plan.image_sha256,
        plan.behavior_goal,
        &plan.control.native_scope,
        super::evidence::task_content(&plan.control.task),
        super::evidence::task_content(&normal.task),
        definitions,
        criteria,
    ))
}

/// Claim a new execution after independent review, keeping the earlier attempt intact.
pub(super) async fn admit(
    origin: &mut PgConnection,
    version: i64,
    admission: &ExperimentAdmission,
    definitions: &impl Serialize,
    (criteria, fixed_criteria, has_related): (&[u8; 32], &[u8; 32], bool),
) -> Result<(), ExperimentError> {
    let locked: Option<i64> = sqlx::query_scalar(
        "SELECT finding_revision FROM finding_investigations
         WHERE finding_revision = $1 AND interrupted_at IS NULL FOR UPDATE",
    )
    .bind(version)
    .fetch_optional(&mut *origin)
    .await?;
    if locked.is_none() {
        return Err(ExperimentError::NotFound);
    }
    let round: i16 = sqlx::query_scalar(
        "SELECT round FROM finding_proposals WHERE finding_revision = $1
           AND (proposal->>'replacement' IS NOT NULL OR jsonb_array_length(proposal->'related_edits')>0)
           ORDER BY round DESC LIMIT 1",
    )
    .bind(version)
    .fetch_optional(&mut *origin)
    .await?
    .ok_or(ExperimentError::NotFound)?;
    let approved: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT FROM finding_task_reviews WHERE finding_revision = $1
         AND criteria_digest = $3 AND fixed_criteria_digest=$5
         AND ($2 = round OR ($2 = 3 AND NOT $4)))",
    )
    .bind(version)
    .bind(round)
    .bind(criteria.as_slice())
    .bind(has_related)
    .bind(fixed_criteria.as_slice())
    .fetch_one(&mut *origin)
    .await?;
    if !approved {
        return Err(ExperimentError::Invalid(
            "the experiment lacks matching independent criteria",
        ));
    }
    let frozen = frozen_plan(&admission.plan, definitions, fixed_criteria)?;
    let prior = sqlx::query_as::<_, Previous>(
        "SELECT experiment_id, round, execution, frozen, stops, revisable
         FROM finding_experiment_attempts WHERE finding_revision=$1
         ORDER BY execution DESC LIMIT 1",
    )
    .bind(version)
    .fetch_optional(&mut *origin)
    .await?;
    let plan = &admission.plan;
    if let Some(prior) = &prior {
        if prior.frozen != frozen {
            return Err(ExperimentError::Invalid(
                "the experiment changed its frozen plan",
            ));
        }
        if prior.experiment_id == plan.id && prior.round == round && prior.stops.is_none() {
            return Ok(());
        }
        let timed_out = prior
            .stops
            .as_ref()
            .is_some_and(|reasons| reasons.0 == [Stop::ExecutionTimedOut]);
        let retryable_timeout = if timed_out && round == prior.round {
            sqlx::query_scalar::<_, i64>(
                "SELECT count(*) FROM finding_experiment_attempts
                 WHERE finding_revision=$1 AND stops=$2",
            )
            .bind(version)
            .bind(Json(vec![Stop::ExecutionTimedOut]))
            .fetch_one(&mut *origin)
            .await?
                == 1
        } else {
            false
        };
        if !(retryable_timeout
            || (round == REPAIR_REVISION && prior.round < round && prior.revisable))
        {
            return Err(ExperimentError::Conflict);
        }
    } else if round == REPAIR_REVISION {
        return Err(ExperimentError::Conflict);
    }
    let execution = prior.map_or(1, |row| row.execution + 1);
    // The same Journal must not switch arms across concurrent Findings.
    for key in sqlx::query_scalar::<_, i64>(
        "SELECT DISTINCT hashtextextended(journal::text, 0)
         FROM unnest(ARRAY[$1::uuid,$2::uuid]) AS journal ORDER BY 1",
    )
    .bind(admission.control.journal_id)
    .bind(admission.treatment.journal_id)
    .fetch_all(&mut *origin)
    .await?
    {
        sqlx::query("SELECT pg_advisory_xact_lock($1)")
            .bind(key)
            .execute(&mut *origin)
            .await?;
    }
    let inserted = sqlx::query(
        "INSERT INTO finding_experiment_attempts
         (finding_revision, round, execution, experiment_id, control_journal, treatment_journal, frozen)
         SELECT $1,$2,$3,$4,$5,$6,$7 WHERE $3 <= 3 AND NOT EXISTS (
             SELECT FROM finding_experiment_attempts
             WHERE control_journal IN ($5,$6) OR treatment_journal IN ($5,$6)
         ) ON CONFLICT DO NOTHING",
    )
    .bind(version)
    .bind(round)
    .bind(execution)
    .bind(plan.id)
    .bind(admission.control.journal_id)
    .bind(admission.treatment.journal_id)
    .bind(frozen.as_slice())
    .execute(origin)
    .await?;
    if inserted.rows_affected() != 1 {
        return Err(ExperimentError::Conflict);
    }
    Ok(())
}

/// Trust only typed failures reported from the supervisor's isolated execution.
#[derive(Clone, Copy, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LocalExecutionStop {
    /// The isolated application reached its deadline and was removed.
    Timeout,
    /// The original copy's observations cannot qualify an independent review.
    ControlCaptureIncomplete,
    /// The edited copy's observations cannot qualify an independent review.
    TreatmentCaptureIncomplete,
}

/// Retain the stop. Only a confirmed local timeout may consume the retry.
///
/// # Errors
/// Rejects active independent review, stale scope, or an unrelated experiment.
pub async fn stop_execution(
    origin: &str,
    finding: &FindingRef,
    id: Uuid,
    reason: LocalExecutionStop,
) -> Result<bool, ExperimentError> {
    let reason = match reason {
        LocalExecutionStop::Timeout => Stop::ExecutionTimedOut,
        LocalExecutionStop::ControlCaptureIncomplete => Stop::ControlCaptureIncomplete,
        LocalExecutionStop::TreatmentCaptureIncomplete => Stop::TreatmentCaptureIncomplete,
    };
    let pool = PgPoolOptions::new()
        .max_connections(1)
        .connect(origin)
        .await?;
    let mut tx = pool.begin().await?;
    let version = parse_revision(&finding.revision)?;
    super::current_finding(&mut tx, &finding.id, version).await?;
    sqlx::query_scalar::<_, i64>(
        "SELECT finding_revision FROM finding_investigations
         WHERE finding_revision=$1 AND interrupted_at IS NULL FOR UPDATE",
    )
    .bind(version)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(ExperimentError::NotFound)?;
    let row = sqlx::query(
        "UPDATE finding_experiment_attempts t SET stops=$3
         WHERE t.finding_revision=$1 AND t.experiment_id=$2 AND t.stops IS NULL
           AND NOT EXISTS (SELECT FROM reserved_work WHERE purpose='verification' AND identity=$2::text)
           AND NOT EXISTS (SELECT FROM finding_experiments WHERE experiment_id=$2)
           AND NOT EXISTS (SELECT FROM finding_experiment_attempts later
             WHERE later.finding_revision=$1 AND later.execution > t.execution)",
    )
    .bind(version)
    .bind(id)
    .bind(Json(vec![reason]))
    .execute(&mut *tx)
    .await?;
    if row.rows_affected() != 1 {
        return Err(ExperimentError::Conflict);
    }
    if reason != Stop::ExecutionTimedOut {
        tx.commit().await?;
        return Ok(false);
    }
    let count: i64 = sqlx::query_scalar(
        "SELECT count(*) FROM finding_experiment_attempts
         WHERE finding_revision=$1 AND stops=$2",
    )
    .bind(version)
    .bind(Json(vec![Stop::ExecutionTimedOut]))
    .fetch_one(&mut *tx)
    .await?;
    tx.commit().await?;
    Ok(count == 1)
}

impl Journal {
    /// Read released comparisons through the same Finding evidence grant.
    pub(crate) async fn repair_attempts(
        revision: i64,
        evidence_readable: bool,
        connection: &mut PgConnection,
    ) -> Result<Vec<RepairAttempt>, Error> {
        let rows = sqlx::query_as::<
            _,
            (
                Uuid,
                i16,
                i16,
                Option<Json<Vec<Stop>>>,
                Option<Json<RecoveryEvidence>>,
                Option<Json<StateGap>>,
                bool,
                bool,
            ),
        >(
            "SELECT t.experiment_id, t.round, t.execution, t.stops,
                CASE WHEN $2 THEN t.evidence END, CASE WHEN $2 THEN t.state_gap END,
                EXISTS(SELECT FROM finding_experiments x WHERE x.experiment_id=t.experiment_id
                       AND x.finding_revision=t.finding_revision),
                $2 AND t.revisable AND EXISTS (
                    SELECT FROM finding_investigations i
                    WHERE i.finding_revision=t.finding_revision AND i.interrupted_at IS NULL
                ) AND NOT EXISTS (
                    SELECT FROM reserved_work w WHERE w.purpose='investigation'
                        AND w.round=3 AND w.identity=t.finding_revision::text
                )
             FROM finding_experiment_attempts t WHERE t.finding_revision=$1 ORDER BY t.execution",
        )
        .bind(revision)
        .bind(evidence_readable)
        .fetch_all(connection)
        .await?;
        Ok(rows
            .into_iter()
            .map(
                |(
                    experiment,
                    round,
                    execution,
                    stops,
                    evidence,
                    state_gap,
                    verified,
                    revisable,
                )| {
                    RepairAttempt {
                        verified,
                        revisable,
                        experiment,
                        candidate: if round == REPAIR_REVISION { 2 } else { 1 },
                        execution: u8::try_from(execution).unwrap_or_default(),
                        stops: stops.map_or_else(Vec::new, |value| value.0),
                        evidence: evidence.map(|value| value.0),
                        state_gap: state_gap.map(|value| value.0),
                    }
                },
            )
            .collect())
    }
}

#[cfg(test)]
mod tests {
    use memscope_protocol::check::{CheckInputDataRef, CheckRef};
    use serde_json::json;
    use uuid::Uuid;

    use super::frozen_plan;
    use crate::experiments::{ArmPlan, BehaviorGoal, CheckPlan, ExperimentPlan, RegressionPlan};

    #[test]
    fn new_run_identities_do_not_thaw_the_questions_clock_or_criteria() {
        let approved = CheckPlan {
            check: CheckRef {
                id: "check".into(),
                revision: "1".into(),
            },
            reference: CheckInputDataRef {
                id: "criteria".into(),
                revision: "1".into(),
            },
        };
        let task = |question| {
            json!({
                "question": question, "request_id": Uuid::new_v4(),
                "reference_date": "2026-03-09"
            })
            .as_object()
            .unwrap()
            .clone()
        };
        let arm = ArmPlan {
            checkpoint_sha256: "baseline".into(),
            native_scope: "collection".into(),
            task: task("What collection is scheduled?"),
            state: approved.clone(),
            behavior: approved.clone(),
            regression: Some(RegressionPlan {
                task: task("How many pallets are scheduled?"),
                behavior: approved,
            }),
        };
        let mut plan = ExperimentPlan {
            id: Uuid::new_v4(),
            comparison_sha256: "candidate-one".into(),
            baseline_sha256: "baseline".into(),
            image_sha256: "target-image".into(),
            behavior_goal: BehaviorGoal::Recovery,
            control: arm.clone(),
            treatment: arm,
        };
        let original = frozen_plan(&plan, &["state", "affected", "normal"], &[0; 32]).unwrap();

        plan.id = Uuid::new_v4();
        plan.comparison_sha256 = "candidate-two".into();
        plan.control
            .task
            .insert("request_id".into(), json!(Uuid::new_v4()));
        assert_eq!(
            original,
            frozen_plan(&plan, &["state", "affected", "normal"], &[0; 32]).unwrap()
        );
        assert_ne!(
            original,
            frozen_plan(&plan, &["state", "affected", "normal"], &[1; 32]).unwrap()
        );

        let normal = &mut plan.control.regression.as_mut().unwrap().task;
        normal.insert("question".into(), json!("Where are the pallets?"));
        assert_ne!(
            original,
            frozen_plan(&plan, &["state", "affected", "normal"], &[0; 32]).unwrap()
        );
        plan.control.regression.as_mut().unwrap().task = task("How many pallets are scheduled?");
        plan.control
            .task
            .insert("reference_date".into(), json!("2026-03-10"));
        assert_ne!(
            original,
            frozen_plan(&plan, &["state", "affected", "normal"], &[0; 32]).unwrap()
        );
    }
}
