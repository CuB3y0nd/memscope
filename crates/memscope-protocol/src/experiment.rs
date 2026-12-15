//! Transport-neutral results for approved read-only experiment comparisons.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::{CheckOutcome, FindingRef, JournalPosition, RuleExplanation, RuleRef, TaskOutcome};

/// Which behavior the owner approves this paired experiment to verify.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BehaviorGoal {
    /// Both copies should satisfy an independently approved normal task.
    Preservation,
    /// The original task should violate the rule in control and satisfy it after treatment.
    Recovery,
}

/// Decision for a bounded state repair and paired behavior comparison.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum VerificationOutcome {
    /// State repair and the admitted behavior goal both held.
    Passed,
    /// The treatment passed and the original behavior violation did not recur in control.
    ControlNotReproduced,
    /// All checks are decisive and at least one did not match its expected outcome.
    NotMet,
    /// One or more required checks is missing or undecidable.
    Inconclusive,
}

/// Select one published comparison within its exact public Finding revision.
#[derive(Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GetExperiment {
    /// Required parent scope of the comparison.
    pub finding: FindingRef,
    /// Exact publication to review.
    pub experiment: ExperimentRef,
}

/// An exact sealed result in the Finding's Journal.
#[derive(Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentRef {
    /// Retained experiment identity.
    #[schemars(with = "String", extend("format" = "uuid"))]
    pub id: Uuid,
    /// Immutable result revision encoded as decimal text.
    pub revision: String,
}

/// One admitted check and its retained independent decision.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentCheck {
    /// Exact CheckResult identifier in the owning arm Journal.
    pub check_id: String,
    /// Exact immutable approved rule in the same arm Journal.
    pub rule: RuleRef,
    /// Name of the approved declaration.
    pub rule_name: String,
    /// The declaration and authored conditions frozen for this comparison.
    pub explanation: RuleExplanation,
    /// Facts established by the subject observation, without private arm content.
    pub observed: ComparedObservation,
    /// Inclusive knowledge boundary for this check in its arm Journal.
    pub through: JournalPosition,
    /// Required decision under the frozen plan.
    pub expected: CheckOutcome,
    /// Actual independently recorded decision.
    pub actual: CheckOutcome,
    /// Evidence limits retained with the check.
    pub gaps: Vec<String>,
}

/// What was checked in a public comparison, independently of the rule verdict.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ComparedObservation {
    /// A complete, identified snapshot at task entry.
    MemorySnapshot {
        /// Number of recorded members in that exact snapshot.
        memories: usize,
    },
    /// The original or regression task's observed termination.
    TaskResult {
        /// How this attempt ended. The separate check establishes correctness.
        outcome: TaskOutcome,
    },
}

/// An approved view of the comparison's retained arm evidence.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentArm {
    /// Check on the actual pre-task snapshot.
    pub state: ExperimentCheck,
    /// Check on the actual main task result.
    pub behavior: ExperimentCheck,
    /// Required later normal task when the plan tests recovery.
    pub regression: Option<ExperimentCheck>,
    /// Reasons the finite capture could not be fully reconciled.
    pub capture_gaps: Vec<String>,
}

/// A sealed comparison with no grants for arm Journal resources.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentReport {
    /// Exact retained result within this authorized history.
    pub reference: ExperimentRef,
    /// Approved interpretation of the original and normal tasks.
    pub goal: BehaviorGoal,
    /// Core's decision from the recorded checks and coverage.
    pub outcome: VerificationOutcome,
    /// Original state and behavior. Absent if no arm was independently bound.
    pub control: Option<ExperimentArm>,
    /// After intervention. Absent if no arm was independently bound.
    pub treatment: Option<ExperimentArm>,
}

/// A sealed comparison and the applicability of its original Finding at read time.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentDetail {
    /// Public Finding revision that authorized this publication.
    pub finding: FindingRef,
    /// Whether the original Finding still applies, independent of the experiment outcome.
    pub finding_current: bool,
    /// The published evidence aligned by verification slot, without any live state claim.
    pub isolated_experiment: ExperimentReview,
}

/// The two sides of one obligation or capture report. A missing arm stays absent.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentPair<T> {
    /// Original copy without the intervention.
    pub control: Option<T>,
    /// Independent copy with the intervention.
    pub treatment: Option<T>,
}

/// Compare the same obligation across both arms without inferring a new verdict.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentReview {
    /// Exact authorized result.
    pub reference: ExperimentRef,
    /// Determines whether behavior tests recovery or preservation.
    pub goal: BehaviorGoal,
    /// Retained decision over all required slots and coverage.
    pub outcome: VerificationOutcome,
    /// Actual task-entry memory checks.
    pub state: ExperimentPair<ExperimentCheck>,
    /// Main task checks under the admitted goal.
    pub behavior: ExperimentPair<ExperimentCheck>,
    /// Later normal task checks. Only recovery requires this slot.
    pub regression: Option<ExperimentPair<ExperimentCheck>>,
    /// Empty means no reported gap. Null means that arm is missing.
    pub capture_gaps: ExperimentPair<Vec<String>>,
}

/// Bounded approved comparison history within one exact Finding revision.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FindingExperiments {
    /// Sealed results ordered by publication, newest first.
    pub experiments: Vec<ExperimentReport>,
    /// Additional eligible results lie outside the returned limit.
    pub truncated: bool,
}
