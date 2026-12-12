//! Evaluate typed clauses against immutable task termination evidence.

use memscope_protocol::{EventRef, Observation, ObservationEvent, TaskOutcome};
use thiserror::Error;

use super::{Binary, CompiledRule, Node, Value};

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
    /// The selected expression requires evidence or an evaluator unavailable locally.
    #[error("CAPABILITY_GAP: outside the local task outcome evaluator")]
    CapabilityGap,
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
    /// Rejects incompatible subjects and reports a capability gap for checks
    /// that require a resolver. Static acceptance cannot supply missing evidence.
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
        if self.subject != "TaskResult" {
            return Err(EvaluationError::CapabilityGap);
        }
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
        let mut evaluation = TaskEvaluation {
            outcome,
            nodes: &self.nodes,
            values: vec![None; self.nodes.len()],
        };
        if let Some(when) = self.when
            && !evaluation.boolean(when)?
        {
            return Ok(result);
        }
        result.outcome = CheckOutcome::Satisfied;
        for &requirement in &self.requirements {
            result.evaluated_requirements += 1;
            if !evaluation.boolean(requirement)? {
                result.outcome = CheckOutcome::Violated;
                break;
            }
        }
        Ok(result)
    }
}

/// Locally decidable values. Unavailable evidence must never equal itself.
#[derive(Clone, Copy, PartialEq)]
enum Scalar {
    /// A known Boolean value.
    Boolean(bool),
    /// A member of the protocol's task outcome enum.
    Outcome(TaskOutcome),
}

/// A memo belongs to one subject only. Lazy bindings reuse their checked node
/// so repeated references need no repeated evaluation or tree expansion.
struct TaskEvaluation<'a> {
    /// Actual observed termination.
    outcome: TaskOutcome,
    /// Immutable, acyclic rule expressions.
    nodes: &'a [Node],
    /// Values already demanded by this branch.
    values: Vec<Option<Scalar>>,
}

impl TaskEvaluation<'_> {
    /// Resolve a clause only when control reaches it.
    fn boolean(&mut self, id: usize) -> Result<bool, EvaluationError> {
        match self.resolve(id)? {
            Scalar::Boolean(value) => Ok(value),
            Scalar::Outcome(_) => Err(EvaluationError::CapabilityGap),
        }
    }

    /// Evaluate in source order and stop before any unnecessary resolver request.
    fn resolve(&mut self, id: usize) -> Result<Scalar, EvaluationError> {
        if let Some(value) = self.values[id] {
            return Ok(value);
        }
        let value = match self.nodes[id].value {
            Value::Boolean(value) => Scalar::Boolean(value),
            Value::Outcome(value) => Scalar::Outcome(value),
            Value::ObservedOutcome => Scalar::Outcome(self.outcome),
            Value::Not(child) => Scalar::Boolean(!self.boolean(child)?),
            Value::Binary(ref operator, left, right) => Scalar::Boolean(match operator {
                Binary::And => self.boolean(left)? && self.boolean(right)?,
                Binary::Or => self.boolean(left)? || self.boolean(right)?,
                Binary::Equal => self.resolve(left)? == self.resolve(right)?,
                Binary::Different => self.resolve(left)? != self.resolve(right)?,
            }),
            Value::Unavailable | Value::Path(_) | Value::EventKind(_) => {
                return Err(EvaluationError::CapabilityGap);
            }
        };
        self.values[id] = Some(value);
        Ok(value)
    }
}
