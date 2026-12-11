//! Evaluate typed clauses against immutable task termination evidence.

use memscope_protocol::{EventRef, Observation, ObservationEvent, TaskOutcome};
use thiserror::Error;

use super::{Boolean, CompiledRule, OutcomeValue};

/// Result of applying one compiled rule to its selected observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CheckOutcome {
    /// The rule applied and every requirement was true.
    Satisfied,
    /// The rule applied and an evaluated requirement was false.
    Violated,
    /// The observed subject made the applicability condition false.
    NotApplicable,
    /// The required observation was unavailable.
    Inconclusive,
}

/// The outcome and subject reference for this pure evaluation.
///
/// The caller supplies the already authorized subject. Binding approval,
/// Journal boundaries and persisted check revisions are owned by Core.
#[derive(Debug)]
pub struct Evaluation {
    /// Four-way rule outcome.
    pub outcome: CheckOutcome,
    /// Immutable subject reference, when the selected observation was available.
    pub evidence: Option<EventRef>,
    /// Number of requirement clauses evaluated in order, including the first false clause.
    pub evaluated_requirements: usize,
}

/// A mismatch between the observation and the selected rule.
#[derive(Debug, Error)]
pub enum EvaluationError {
    /// The observation's variant does not match the declared subject.
    #[error("the selected observation is not a TaskResult")]
    SubjectMismatch,
}

impl CompiledRule {
    /// Evaluate the rule against one selected, authorized task result.
    ///
    /// Supply the registered source ID and observation from the same authorized
    /// Journal row, at the binding's knowledge boundary. The evidence reference
    /// uses that source and the observation's own source-local event ID. Pass
    /// `None` when the selected event is unavailable to obtain an inconclusive
    /// evaluation.
    /// This method does not read the Journal or interact with the Target.
    ///
    /// # Errors
    ///
    /// Rejects an observation with a variant other than `TaskResult`.
    pub fn evaluate(
        &self,
        subject: Option<(&str, &Observation)>,
    ) -> Result<Evaluation, EvaluationError> {
        let Some((source_id, event)) = subject else {
            return Ok(Evaluation {
                outcome: CheckOutcome::Inconclusive,
                evidence: None,
                evaluated_requirements: 0,
            });
        };
        let ObservationEvent::TaskResult { outcome, .. } = event.payload else {
            return Err(EvaluationError::SubjectMismatch);
        };
        let mut result = Evaluation {
            outcome: CheckOutcome::NotApplicable,
            evidence: Some(EventRef {
                source_id: source_id.to_owned(),
                event_id: event.event_id.clone(),
            }),
            evaluated_requirements: 0,
        };
        if self
            .when
            .as_ref()
            .is_some_and(|when| !when.evaluate(outcome))
        {
            return Ok(result);
        }

        result.outcome = CheckOutcome::Satisfied;
        for requirement in &self.requirements {
            result.evaluated_requirements += 1;
            if !requirement.evaluate(outcome) {
                result.outcome = CheckOutcome::Violated;
                break;
            }
        }
        Ok(result)
    }
}

impl Boolean {
    /// Evaluate a typed Boolean with left-to-right short-circuiting.
    fn evaluate(&self, outcome: TaskOutcome) -> bool {
        match self {
            Self::Literal(value) => *value,
            Self::Not(operand) => !operand.evaluate(outcome),
            Self::And(left, right) => left.evaluate(outcome) && right.evaluate(outcome),
            Self::Or(left, right) => left.evaluate(outcome) || right.evaluate(outcome),
            Self::CompareTruth {
                left,
                right,
                negate,
            } => (left.evaluate(outcome) == right.evaluate(outcome)) != *negate,
            Self::CompareOutcome {
                left,
                right,
                negate,
            } => (left.evaluate(outcome) == right.evaluate(outcome)) != *negate,
        }
    }
}

impl OutcomeValue {
    /// Read the actual observed enum or a compiled enum constant.
    fn evaluate(&self, observed: TaskOutcome) -> TaskOutcome {
        match self {
            Self::Field => observed,
            Self::Constant(outcome) => *outcome,
        }
    }
}
