//! Results of selected checks on recorded task termination.

use serde::{Deserialize, Serialize};

use crate::{EventRef, JournalPosition, ProducerSequence, TaskOutcome};

/// Decision from applying one approved rule to one actual subject.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckOutcome {
    /// The rule applied and all requirements evaluated to true.
    Satisfied,
    /// The rule applied and at least one requirement evaluated to false.
    Violated,
    /// The rule was applicable but some required evidence could not be resolved.
    Inconclusive,
    /// The applicability condition evaluated to false.
    NotApplicable,
}

/// Immutable result of a local Selected check. The subject's coverage claims
/// remain in the Journal, separately from this rule's conclusion.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckResult {
    /// Opaque result identity assigned by Core.
    pub check_id: String,
    /// Approved and frozen binding identity.
    pub rule_id: String,
    /// Name of the selected declaration in the approved source.
    pub rule_name: String,
    /// Operator's recorded reason for approving this obligation.
    pub approval_basis: String,
    /// Exact source-local task result evaluated by this check.
    pub subject: EventRef,
    /// Inclusive knowledge boundary chosen for the check.
    pub through: JournalPosition,
    /// Server time when this result was evaluated.
    pub checked_at: String,
    /// Terminal outcome recorded at the referenced event.
    pub observed_outcome: TaskOutcome,
    /// Recorded sequence at that event, present only if this rule reads it.
    pub observed_sequence: Option<ProducerSequence>,
    /// Outcome of applying the approved rule.
    pub outcome: CheckOutcome,
    /// Evaluated requirements in source order. Null means evidence was lacking.
    pub requirements: Vec<Option<bool>>,
}
