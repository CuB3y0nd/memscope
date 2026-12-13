//! Owner-facing plan and immutable evidence references for a paired experiment.

use std::collections::BTreeMap;

use memscope_protocol::{
    CheckOutcome, EventRef, JournalPosition, RuleInputDataRef, RuleInputRef, RuleRef,
};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use uuid::Uuid;

use super::{CaptureEnd, ProducerEnding};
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
    /// Exact scoped control inputs.
    pub control: ArmPlan,
    /// Exact scoped treatment inputs.
    pub treatment: ArmPlan,
}

/// One task and its two independently approved checks in a single Journal.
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
}

/// Independently approved rule and its fixed ordered input identity.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckPlan {
    /// Actual immutable rule approval in the selected Journal.
    pub rule: RuleRef,
    /// Exact independent data revision approved before dispatch in this Journal.
    pub reference: RuleInputDataRef,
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

/// Submit two actual stored check IDs. Core resolves the evidence.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BindArm {
    /// Previously admitted arm.
    pub arm: Arm,
    /// Check on the native state observed at task entry.
    pub state_check_id: String,
    /// Check on the actual terminal result of that same task.
    pub behavior_check_id: String,
    /// Finite completion claims keyed by registered source, as received by the local Runner.
    pub capture_completion: BTreeMap<String, Option<ProducerEnding>>,
}

/// An exact independently evaluated check and its observation in the arm.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CheckEvidence {
    /// Stored CheckResult identity in the admitted Journal.
    pub check_id: String,
    /// Actual observed subject selected by that check.
    pub subject: EventRef,
    /// Exact applicability binding recorded by the check.
    pub input: RuleInputRef,
    /// Fixed Journal boundary of that check revision.
    pub through: JournalPosition,
    /// Retained independent decision.
    pub outcome: CheckOutcome,
    /// Evidence limits recorded by the independent check.
    pub gaps: Vec<String>,
}

/// The actual task and its two immutable results.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ArmVerification {
    /// Actual correlated execution run.
    pub run_id: String,
    /// Actual before-task checkpoint decision.
    pub state: CheckEvidence,
    /// Actual normal task decision.
    pub behavior: CheckEvidence,
    /// Independent record of each source's ending evidence at the binding cut.
    pub capture: CaptureEnd,
}

impl ArmVerification {
    /// Compare a retry with the immutable original input, including absent reports.
    pub(super) fn matches_binding(&self, binding: &BindArm) -> bool {
        self.state.check_id == binding.state_check_id
            && self.behavior.check_id == binding.behavior_check_id
            && self.capture.matches_claims(&binding.capture_completion)
    }
}

/// Decision for this bounded repair and normal-regression verification.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum VerificationOutcome {
    /// The control reproduced the state violation, treatment repaired it, and both normal tasks passed.
    Passed,
    /// All checks are decisive and at least one did not match its expected outcome.
    NotMet,
    /// One or more required checks is missing or undecidable.
    Inconclusive,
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
    /// Aggregate of the four required slots.
    pub outcome: VerificationOutcome,
}

/// Require the original violation, state correction and two normal results.
///
/// Missing and undecidable checks cannot support acceptance.
pub fn verdict(
    control: Option<&ArmVerification>,
    treatment: Option<&ArmVerification>,
) -> VerificationOutcome {
    use CheckOutcome::{Inconclusive, NotApplicable, Satisfied, Violated};

    let (Some(control), Some(treatment)) = (control, treatment) else {
        return VerificationOutcome::Inconclusive;
    };
    let checks = [
        &control.state,
        &control.behavior,
        &treatment.state,
        &treatment.behavior,
    ];
    if !control.capture.complete()
        || !treatment.capture.complete()
        || checks.iter().any(|check| {
            !check.gaps.is_empty() || matches!(check.outcome, Inconclusive | NotApplicable)
        })
    {
        VerificationOutcome::Inconclusive
    } else if checks.map(|check| check.outcome) == [Violated, Satisfied, Satisfied, Satisfied] {
        VerificationOutcome::Passed
    } else {
        VerificationOutcome::NotMet
    }
}
