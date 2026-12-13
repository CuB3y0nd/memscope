//! Immutable results of selected checks on observed evidence.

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
    /// Insufficient evidence to establish applicability or the requirement result.
    Inconclusive,
    /// The applicability condition evaluated to false.
    NotApplicable,
}

/// Immutable result of a Selected check. Details are scoped to the subject and
/// reader. The public preview exposes only task termination details.
#[derive(Debug, Deserialize, Serialize)]
pub struct CheckResult<Details = TaskResultDetails> {
    /// Opaque result identity assigned by Core.
    pub check_id: String,
    /// Approved and frozen binding identity.
    pub rule_id: String,
    /// Name of the selected declaration in the approved source.
    pub rule_name: String,
    /// Exact source-local observation evaluated by this check.
    pub subject: EventRef,
    /// Inclusive knowledge boundary chosen for the check.
    pub through: JournalPosition,
    /// Server time when this result was evaluated.
    pub checked_at: String,
    /// Outcome of applying the approved rule.
    pub outcome: CheckOutcome,
    /// Evaluated requirements in source order. Null means evidence was lacking.
    pub requirements: Vec<Option<bool>>,
    /// Subject-specific evidence and evaluation details.
    #[serde(flatten)]
    pub details: Details,
}

/// Observed task termination details admitted to the ordinary read surface.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TaskResultDetails {
    /// Terminal outcome recorded at the referenced event.
    pub observed_outcome: TaskOutcome,
    /// The evaluator reached the producer sequence field.
    pub sequence_read: bool,
    /// Recorded sequence when read and available.
    pub observed_sequence: Option<ProducerSequence>,
}
