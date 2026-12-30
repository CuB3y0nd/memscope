//! Owner-facing plan and immutable evidence references for a paired experiment.

use memscope_protocol::check::{CheckInputDataRef, CheckInputRef, CheckOutcome, CheckRef};
use memscope_protocol::evidence::{EventRef, JournalPosition};
use memscope_protocol::experiment::{BehaviorGoal, VerificationOutcome};
use memscope_protocol::finding::InvestigationStop as Stop;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use uuid::Uuid;

use super::{AttemptCompletion, CaptureEnd};

/// One fixed pair and its approved verification inputs.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentPlan {
    /// Stable identity supplied for exact admission retries.
    pub id: Uuid,
    /// Digest of the observed comparison from which both checkpoints derive.
    pub comparison_sha256: String,
    /// Digest of their common native baseline.
    pub baseline_sha256: String,
    /// Digest of the immutable application image.
    pub image_sha256: String,
    /// Expected control behavior frozen before either task executes.
    pub behavior_goal: BehaviorGoal,
    /// Exact scoped control inputs.
    pub control: ArmPlan,
    /// Exact scoped treatment inputs.
    pub treatment: ArmPlan,
}

/// Ordered tasks and their independently approved checks in one Journal.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ArmPlan {
    /// Digest of the admitted native checkpoint manifest.
    pub checkpoint_sha256: String,
    /// Native collection expected at the observed checkpoint.
    pub native_scope: String,
    /// Complete task entry object reserved before dispatch.
    pub task: Map<String, Value>,
    /// State slot before the frozen task.
    pub state: CheckPlan,
    /// Behavior slot for the terminal result of the same task.
    pub behavior: CheckPlan,
    /// Required same-copy normal task for a behavior recovery experiment.
    pub regression: Option<RegressionPlan>,
}

/// One independently approved normal task following the repaired task.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RegressionPlan {
    /// Exact application input reserved before either arm executes.
    pub task: Map<String, Value>,
    /// Independent approval for the terminal result of this normal task.
    pub behavior: CheckPlan,
}

/// Independently approved check and its fixed ordered input identity.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckPlan {
    /// Actual immutable check approval in the selected Journal.
    pub check: CheckRef,
    /// Exact independent data revision approved before dispatch in this Journal.
    pub reference: CheckInputDataRef,
}

/// Scope and knowledge boundary fixed at admission.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct JournalAdmission {
    /// Database identity generated when the Journal was initialized.
    pub journal_id: Uuid,
    /// Last committed observation position before admission.
    pub through: JournalPosition,
    /// Registered source for approved native observations.
    pub backend_source: String,
    /// Registered source for the approved task.
    pub execution_source: String,
}

/// Admitted immutable plan and its two scope bindings.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ExperimentAdmission {
    /// Exact approved plan.
    pub plan: ExperimentPlan,
    /// Control Journal identity and cutoff.
    pub control: JournalAdmission,
    /// Treatment Journal identity and cutoff.
    pub treatment: JournalAdmission,
    /// The independently approved scope fixed before either task ran.
    pub scope: ExperimentScope,
}

/// Visibility and exact origin authority fixed at experiment admission.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind")]
pub enum ExperimentScope {
    /// Held checks and their outcomes may only be read by the local owner.
    Held,
    /// The public origin Finding whose owner approved this comparison.
    Finding {
        /// Origin Journal identity, distinct from both arm Journals.
        journal_id: Uuid,
        /// Stable Finding identity in that Journal.
        finding_id: String,
        /// Exact Finding revision encoded as decimal text.
        revision: String,
        /// Original independently established public violation.
        check_id: String,
        /// The owner readback proving the selected write was present at freeze.
        /// It is admitted separately and cannot move the original check cutoff.
        baseline_readback: Option<EventRef>,
    },
}

/// Selects an already admitted Journal and its fixed expectation.
#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Arm {
    /// Unmodified control.
    Control,
    /// Native replacement treatment.
    Treatment,
}

impl Arm {
    /// Stable persistence name for the physical arm.
    pub(super) fn key(self) -> &'static str {
        match self {
            Self::Control => "control",
            Self::Treatment => "treatment",
        }
    }

    /// Select the matching admitted plan and scope together.
    pub(super) fn select(self, admission: &ExperimentAdmission) -> (&ArmPlan, &JournalAdmission) {
        match self {
            Self::Control => (&admission.plan.control, &admission.control),
            Self::Treatment => (&admission.plan.treatment, &admission.treatment),
        }
    }
}

/// Submit actual stored check IDs. Core resolves their evidence and ordering.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BindArm {
    /// Previously admitted arm.
    pub arm: Arm,
    /// Check on the native state observed at task entry.
    pub state_check_id: String,
    /// Check on the actual terminal result of that same task.
    pub behavior_check_id: String,
    /// Check on the later normal task, required under a recovery plan.
    pub regression_check_id: Option<String>,
    /// Finite completion claims keyed by registered source, as received by the local Runner.
    pub capture_completion: AttemptCompletion,
}

/// An exact independently evaluated check and its observation in the arm.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CheckEvidence {
    /// Stored CheckResult identity in the admitted Journal.
    pub check_id: String,
    /// Actual observed subject selected by that check.
    pub subject: EventRef,
    /// Exact applicability binding recorded by the check.
    pub input: CheckInputRef,
    /// Fixed Journal boundary of that check revision.
    pub through: JournalPosition,
    /// Retained independent decision.
    pub outcome: CheckOutcome,
    /// Exact native records selected by a focused state check, in plan order.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub state_records: Vec<String>,
    /// Truth of each source-backed correction criterion on this exact record.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub state_corrections: Option<Vec<Option<bool>>>,
    /// Whether a scoped verdict could not cite authorized evidence.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub state_scope_invalid: bool,
    /// For an affected answer, whether each exact fault was present.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub target_faults: Option<Vec<Option<bool>>>,
    /// Evidence limits recorded by the independent check.
    pub gaps: Vec<String>,
}

impl CheckEvidence {
    /// Compare every targeted fault with the presence required on this copy.
    pub(super) fn faults_match(&self, present: bool) -> Option<bool> {
        let faults = self
            .target_faults
            .as_ref()
            .filter(|values| !values.is_empty())?;
        if faults.contains(&Some(!present)) {
            Some(false)
        } else if faults.contains(&None) {
            None
        } else {
            Some(true)
        }
    }

    /// A corrected answer must be valid overall and free of the targeted faults.
    pub(super) fn corrected_answer(&self) -> CheckOutcome {
        use CheckOutcome::{Inconclusive, Satisfied, Violated};
        match (self.outcome, self.faults_match(false)) {
            (Violated, _) | (_, Some(false)) => Violated,
            (Satisfied, Some(true)) if self.gaps.is_empty() => Satisfied,
            _ => Inconclusive,
        }
    }
}

/// The actual tasks and their immutable results.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ArmVerification {
    /// Actual correlated execution run.
    pub run_id: String,
    /// Actual before-task checkpoint decision.
    pub state: CheckEvidence,
    /// Actual task decision under the frozen behavior goal.
    pub behavior: CheckEvidence,
    /// Independently verified subsequent normal task, if admitted.
    pub regression: Option<RegressionEvidence>,
    /// Independent record of each source's ending evidence at the binding cut.
    pub capture: CaptureEnd,
}

/// Actual later execution and result of the frozen normal task.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct RegressionEvidence {
    /// Correlated execution identity in the same restored arm.
    pub run_id: String,
    /// Exact terminal result checked against the separate normal obligation.
    pub behavior: CheckEvidence,
}

impl ArmVerification {
    /// Compare a retry with the immutable original input, including absent reports.
    pub(crate) fn matches_binding(&self, binding: &BindArm) -> Result<bool, serde_json::Error> {
        Ok(self.state.check_id == binding.state_check_id
            && self.behavior.check_id == binding.behavior_check_id
            && self.regression.as_ref().map(|task| &task.behavior.check_id)
                == binding.regression_check_id.as_ref()
            && self.capture.matches_claims(&binding.capture_completion)?)
    }
}

/// A retained plan and its verified arm selections.
#[derive(Debug, Serialize)]
pub struct ExperimentVerification {
    /// Immutable admission boundary and inputs.
    pub admission: ExperimentAdmission,
    /// Observed control results, if admitted.
    pub control: Option<ArmVerification>,
    /// Observed treatment results, if admitted.
    pub treatment: Option<ArmVerification>,
    /// Aggregate of every required slot in the frozen plan.
    pub outcome: VerificationOutcome,
}

/// Apply the frozen recovery obligations and retain every failed condition.
/// Missing evidence cannot establish either a regression or successful recovery.
pub fn recovery_stops(
    control: Option<&ArmVerification>,
    treatment: Option<&ArmVerification>,
) -> Vec<Stop> {
    assess(BehaviorGoal::Recovery, control, treatment).1
}

/// Require the original state violation, state correction and the frozen behavior goal.
pub fn verdict(
    goal: BehaviorGoal,
    control: Option<&ArmVerification>,
    treatment: Option<&ArmVerification>,
) -> VerificationOutcome {
    assess(goal, control, treatment).0
}

/// A single decision supplies the eligibility gate and the public explanation.
/// A normal task that already failed on the control establishes no regression.
fn assess(
    goal: BehaviorGoal,
    control: Option<&ArmVerification>,
    treatment: Option<&ArmVerification>,
) -> (VerificationOutcome, Vec<Stop>) {
    use CheckOutcome::{Satisfied, Violated};

    let (Some(control), Some(treatment)) = (control, treatment) else {
        return (VerificationOutcome::Inconclusive, vec![Stop::Inconclusive]);
    };
    let mut reasons = evidence_gaps(goal, control, treatment);
    if !reasons.is_empty() {
        return (VerificationOutcome::Inconclusive, reasons);
    }
    if control.state.outcome == Satisfied
        || control
            .state
            .state_corrections
            .as_ref()
            .is_some_and(|criteria| criteria.iter().any(|holds| *holds != Some(false)))
    {
        reasons.push(Stop::StateNotReproduced);
    }
    if treatment.state.outcome == Violated {
        reasons.push(Stop::StateNotFixed);
    }
    let corrected = match goal {
        BehaviorGoal::Preservation => treatment.behavior.outcome,
        BehaviorGoal::Recovery => treatment.behavior.corrected_answer(),
    };
    if corrected == Violated {
        reasons.push(Stop::AnswerNotFixed);
    }
    let failed_control = control
        .regression
        .as_ref()
        .is_some_and(|task| task.behavior.outcome == Violated);
    let failed_treatment = treatment
        .regression
        .as_ref()
        .is_some_and(|task| task.behavior.outcome == Violated);
    if failed_control {
        reasons.push(Stop::BaselineFailed);
    } else if failed_treatment {
        reasons.push(Stop::Regression);
    }
    let failed = !reasons.is_empty();
    if goal == BehaviorGoal::Recovery && control.behavior.faults_match(true) == Some(false) {
        if !failed
            && control.behavior.faults_match(false) == Some(true)
            && !control.state.state_records.is_empty()
            && control.state.state_records == treatment.state.state_records
        {
            return (VerificationOutcome::StateCorrectionVerified, reasons);
        }
        reasons.push(Stop::ImpactNotReproduced);
    }
    let outcome =
        if failed || (goal == BehaviorGoal::Preservation && control.behavior.outcome == Violated) {
            VerificationOutcome::NotMet
        } else if !reasons.is_empty() {
            VerificationOutcome::ControlNotReproduced
        } else {
            VerificationOutcome::Passed
        };
    (outcome, reasons)
}

/// Report only the affected slots. A capture gap cannot establish a failed check.
fn evidence_gaps(
    goal: BehaviorGoal,
    control: &ArmVerification,
    treatment: &ArmVerification,
) -> Vec<Stop> {
    use CheckOutcome::{Inconclusive, NotApplicable};
    use Stop::{
        ControlAffectedAnswerUndetermined, ControlCaptureIncomplete,
        ControlNormalAnswerUndetermined, ControlStateUndetermined,
        TreatmentAffectedAnswerUndetermined, TreatmentCaptureIncomplete,
        TreatmentNormalAnswerUndetermined, TreatmentStateUndetermined,
    };

    let undetermined = |check: &CheckEvidence| {
        !check.gaps.is_empty() || matches!(check.outcome, Inconclusive | NotApplicable)
    };
    let mut gaps = Vec::new();
    for (copy, original, capture, state, affected, normal) in [
        (
            control,
            true,
            ControlCaptureIncomplete,
            ControlStateUndetermined,
            ControlAffectedAnswerUndetermined,
            ControlNormalAnswerUndetermined,
        ),
        (
            treatment,
            false,
            TreatmentCaptureIncomplete,
            TreatmentStateUndetermined,
            TreatmentAffectedAnswerUndetermined,
            TreatmentNormalAnswerUndetermined,
        ),
    ] {
        if !copy.capture.complete() {
            gaps.push(capture);
        }
        if copy.state.state_scope_invalid {
            gaps.push(if original {
                Stop::ControlStateReviewOutOfScope
            } else {
                Stop::TreatmentStateReviewOutOfScope
            });
        } else if undetermined(&copy.state)
            || copy
                .state
                .state_corrections
                .as_ref()
                .is_some_and(|criteria| criteria.contains(&None))
        {
            gaps.push(state);
        }
        let affected_undetermined = match goal {
            BehaviorGoal::Preservation => undetermined(&copy.behavior),
            BehaviorGoal::Recovery if original => copy.behavior.faults_match(true).is_none(),
            BehaviorGoal::Recovery => copy.behavior.corrected_answer() == Inconclusive,
        };
        if affected_undetermined {
            gaps.push(affected);
        }
        if copy.regression.as_ref().map_or_else(
            || goal == BehaviorGoal::Recovery,
            |task| undetermined(&task.behavior),
        ) {
            gaps.push(normal);
        }
    }
    gaps
}
