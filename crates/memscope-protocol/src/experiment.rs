//! Transport-neutral results for approved read-only experiment comparisons.

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::check::review::AnswerIssue;
use crate::check::{CheckExplanation, CheckOutcome, CheckRef};
use crate::evidence::{EventRef, JournalPosition};
use crate::investigation::proposal::PatchEdit;
use crate::observation::TaskOutcome;

/// Which behavior the owner approves this paired experiment to verify.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BehaviorGoal {
    /// Both copies should satisfy an independently approved normal task.
    Preservation,
    /// Control should reproduce the targeted fault and the edit should correct the answer.
    Recovery,
}

/// Decision for a bounded state repair and paired behavior comparison.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum VerificationOutcome {
    /// State repair and the admitted behavior goal both held.
    Passed,
    /// The exact stored record was corrected and normal behavior held.
    /// The affected task did not reproduce the fault on either copy.
    StateCorrectionVerified,
    /// The treatment passed and the original behavior violation did not recur in control.
    ControlNotReproduced,
    /// All checks are decisive and at least one did not match its expected outcome.
    NotMet,
    /// One or more required checks is missing or undecidable.
    Inconclusive,
}

impl VerificationOutcome {
    /// Either verified scope can qualify a sealed set for approval.
    #[must_use]
    pub fn qualifies_repair(self) -> bool {
        matches!(self, Self::Passed | Self::StateCorrectionVerified)
    }
}

/// An exact sealed result in the Finding's Journal.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExperimentRef {
    /// Retained experiment identity.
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
    /// Exact immutable approved check in the same arm Journal.
    pub check: CheckRef,
    /// Name of the approved declaration.
    pub check_name: String,
    /// The declaration and authored conditions frozen for this comparison.
    pub explanation: CheckExplanation,
    /// Facts established by the subject observation, without private arm content.
    pub observed: ComparedObservation,
    /// Inclusive knowledge boundary for this check in its arm Journal.
    pub through: JournalPosition,
    /// Required decision under the frozen plan.
    pub expected: CheckOutcome,
    /// Independently established decision for this slot of the comparison.
    pub actual: CheckOutcome,
    /// Evidence limits retained with the check.
    pub gaps: Vec<String>,
}

/// What was checked in a public comparison, independently of the check verdict.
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

/// Exact before-and-after observations that a local owner approved for display.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecoveryEvidence {
    /// Body of the reviewed native record in the unmodified checkpoint.
    pub original_memory: String,
    /// Body of the same native record in the corrected checkpoint.
    pub replacement_memory: String,
    /// Literal edits from the exact tested candidate, published with its bodies.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub edits: Vec<PatchEdit>,
    /// Any other changed records released with this exact comparison.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub related_changes: Vec<RecoveryChange>,
    /// The shared affected task and its recorded answers.
    pub affected: ComparedAnswers,
    /// The shared normal task and its recorded answers.
    pub normal: ComparedAnswers,
    /// Independently authorized input evidence for a failed affected task.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub answer_trace: Option<AnswerTrace>,
}

/// A released change to a record related to the primary Finding.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecoveryChange {
    /// Original independently reviewed write in the investigation Journal.
    pub subject: EventRef,
    /// Observed native body before the verified edit.
    pub original_memory: String,
    /// Observed native body after the verified edit.
    pub replacement_memory: String,
}

/// One part of the exact set retained in the owner-only execution contract.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NativeReplacement {
    /// Identity in the experiment's qualified native scope.
    pub native_id: String,
    /// Required old body alongside the complete baseline digest.
    pub original_memory: String,
    /// Exact new body observed on the verified treatment.
    pub replacement_memory: String,
}

/// Retained model inputs belonging to the two already published answers.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AnswerTrace {
    /// The unmodified copy's input and review annotation.
    pub original: AnswerInput,
    /// The edited copy's input and review annotation.
    pub corrected: AnswerInput,
}

/// A complete, observed selection from one native retrieval.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AnswerInput {
    /// Number of native candidates in the same retrieval.
    pub retrieved: usize,
    /// Exact fragments sent to the model, in submission order.
    pub submitted: Vec<SubmittedMemory>,
    /// A verified passage in the corresponding failed answer.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub review: Option<AnswerReview>,
}

/// One verified fragment from a native recall slot.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SubmittedMemory {
    /// Zero-based position in the actual native recall list.
    pub recall_position: usize,
    /// Text actually submitted at the client boundary.
    pub text: String,
    /// This slot contains the record edited for the comparison.
    pub edited: bool,
    /// Descriptive wording verified in both the answer and this input.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub shared_excerpt: Option<String>,
}

/// Public annotation with exact text and the reviewer's bounded judgment.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AnswerReview {
    /// Why the displayed wording failed review.
    pub kind: AnswerIssue,
    /// Exact wording in the recorded answer.
    pub excerpt: String,
}

/// A single approved input field and the terminal texts from both copies.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ComparedAnswers {
    /// Exact text present at both application task entries.
    pub task: String,
    /// Recorded answer from the unmodified copy.
    pub original: String,
    /// Recorded answer from the copy with the replacement.
    pub corrected: String,
}

/// What the owner can verify about one authorized repair at this read.
///
/// A permission, a native commit and a successful recheck are independent
/// milestones. Never infer the last two from a passing comparison.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RepairState {
    /// Permission was recorded for this comparison and has not expired.
    Approved,
    /// The recorded expiry has elapsed.
    Expired,
    /// The original Finding no longer has a current decision.
    Stale,
    /// Issued the only execution permit. A lost receipt must be reconciled.
    Applying,
    /// A native precondition failed before the application could commit.
    Rejected,
    /// The executor could not determine whether the edit committed.
    Unknown,
    /// Only part of the native operation was confirmed.
    Partial,
    /// A new, matching native write was observed. Behavior still needs verification.
    Committed,
    /// Approved fresh tasks were reserved on the repaired target.
    Rechecking,
    /// The native edit committed but the fresh recheck could not finish.
    RecheckUnavailable,
    /// The new state and both fresh tasks passed with complete evidence.
    Verified,
    /// Verification did not establish recovery and preservation.
    Failed,
}

/// Newly observed effects of the authorized native edit on the target.
/// These outcomes come from a separate run after the actual commit.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecheckResult {
    /// Independently checked state of the target at fresh task entry.
    pub state: CheckOutcome,
    /// Outcome of the original task after application.
    pub behavior: CheckOutcome,
    /// Outcome of the unchanged, previously passing task.
    pub regression: CheckOutcome,
    /// Whether both producers reconciled all submitted activity.
    pub capture_complete: bool,
    /// The fresh state review exceeded the frozen evidence scope.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub state_scope_invalid: bool,
}

/// Independent authorization and follow-up progress for a single target.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RepairApproval {
    /// The label of the only registered target to which the approval applies.
    pub target_label: String,
    /// Approval expiry as decimal Unix seconds.
    pub expires_at: String,
    /// Current disposition with respect to expiry and Finding validity.
    pub state: RepairState,
    /// Only populated after fresh checks. No executor permissions or raw data.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub recheck: Option<RecheckResult>,
}

/// Deployment-scoped offer for the stopped instance bound to this comparison.
/// It is displayed only after a qualified native recovery has been published.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RepairOffer {
    /// Identity carried back in a decision to prevent target substitution.
    pub target_id: Uuid,
    /// Owner-approved name of the stopped instance.
    pub target_label: String,
    /// A declined offer is terminal and cannot grant execution.
    pub declined: bool,
}

/// The only decision an operator may make about a verified replacement.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RepairChoice {
    /// Authorize a single executor claim within ten minutes.
    Approve,
    /// Keep the evidence and leave the target untouched.
    Decline,
}

/// The server resolves the change and expiry from the exact publication.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RepairDecision {
    /// Must match the registered, stopped instance shown to the operator.
    pub target_id: Uuid,
    /// No replacement text or executable parameters can be supplied here.
    pub decision: RepairChoice,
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
    /// Narrow owner-approved text. Never grants access to either arm.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub recovery: Option<RecoveryEvidence>,
    /// Current Workbench-only decision, never included in an Analyst response.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub repair_offer: Option<RepairOffer>,
    /// Separately granted permission for a dedicated target, when recorded.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub repair_approval: Option<RepairApproval>,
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
