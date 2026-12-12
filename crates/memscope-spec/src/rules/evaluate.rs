//! Evaluate typed clauses against immutable task termination evidence.

use memscope_protocol::{EventRef, Observation, ObservationEvent, TaskOutcome};
use thiserror::Error;

use super::{Binary, Collection, CompiledRule, Node, Value};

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

/// Ordered and independently authorized parameter slots. Missing items and a
/// missing tail have different evidence boundaries from a complete empty set.
#[derive(Clone, Copy, Debug)]
pub struct TextSlots<'a> {
    /// Available items in original order, including known missing positions.
    pub items: &'a [Option<&'a str>],
    /// Whether this is the entire collection at the caller's frozen boundary.
    pub complete: bool,
}

impl CompiledRule {
    /// Conservative static warning about the standalone evaluator. This never
    /// implies that Core has granted access or can satisfy the dependency.
    #[must_use]
    pub fn requires_resolver(&self) -> bool {
        self.subject != "TaskResult"
            || self.parameter.is_some()
            || self.nodes.iter().any(|node| match &node.value {
                Value::Call(name, _) => *name != "content.text",
                Value::Field(_, path) => !matches!(
                    path.as_str(),
                    "TaskResult.payload"
                        | "TaskResult.payload.outcome"
                        | "TaskResult.payload.output"
                        | "TaskResult.sequence"
                ),
                _ => false,
            })
    }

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
        self.evaluate_with_input(subject, None)
    }

    /// Evaluate against already authorized, frozen text slots without resolving
    /// facts or reading the Journal. The caller owns binding and coverage checks.
    ///
    /// # Errors
    ///
    /// Returns a capability gap for an unbound required parameter or a primitive
    /// outside the local evaluator. Rejects incompatible observations.
    pub fn evaluate_with_input(
        &self,
        subject: Option<(&str, &Observation)>,
        input: Option<TextSlots<'_>>,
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
            event,
            input,
            nodes: &self.nodes,
            values: vec![None; self.nodes.len()],
            remaining: 10_000,
        };
        if let Some(when) = self.when {
            match evaluation.boolean(when)? {
                Some(true) => {}
                Some(false) => return Ok(result),
                None => {
                    result.outcome = CheckOutcome::Inconclusive;
                    return Ok(result);
                }
            }
        }
        result.outcome = CheckOutcome::Satisfied;
        for &requirement in &self.requirements {
            result.evaluated_requirements += 1;
            match evaluation.boolean(requirement)? {
                Some(false) => {
                    result.outcome = CheckOutcome::Violated;
                    break;
                }
                None => result.outcome = CheckOutcome::Inconclusive,
                Some(true) => {}
            }
        }
        Ok(result)
    }
}

/// Only same-typed, available operands can be compared.
#[derive(Clone, Copy, PartialEq)]
enum Scalar<'a> {
    /// The typed value is unavailable at this evidence boundary.
    Unknown,
    /// A known truth value.
    Boolean(bool),
    /// A nonnegative integer of the checked type.
    Number(u64),
    /// Literal, resolved text or member of a checked enum family.
    Text(&'a str),
}

/// One bounded evaluation of an immutable subject. Memoized expressions belong
/// to their lexical scope, so separate slots never reuse a previous decision.
struct TaskEvaluation<'a> {
    /// The actual task event at the selected boundary.
    event: &'a Observation,
    /// The selected subject's termination.
    outcome: TaskOutcome,
    /// Supplied independent collection, if bound.
    input: Option<TextSlots<'a>>,
    /// Acyclic expressions in dependency order.
    nodes: &'a [Node],
    /// Values already demanded by this branch, indexed by expression.
    values: Vec<Option<Scalar<'a>>>,
    /// One shared step budget across clauses and nested scans.
    remaining: usize,
}

impl<'a> TaskEvaluation<'a> {
    /// Preserve the distinction between an unsupported operation and unknown evidence.
    fn boolean(&mut self, id: usize) -> Result<Option<bool>, EvaluationError> {
        match self.resolve(id)? {
            Scalar::Boolean(value) => Ok(Some(value)),
            Scalar::Unknown => Ok(None),
            _ => Err(EvaluationError::CapabilityGap),
        }
    }

    /// Resolve only demanded expressions. An unsupported external read never
    /// falls back to a similarly named field of the task under evaluation.
    fn resolve(&mut self, id: usize) -> Result<Scalar<'a>, EvaluationError> {
        if let Some(value) = self.values[id] {
            return Ok(value);
        }
        if self.remaining == 0 {
            return Ok(Scalar::Unknown);
        }
        self.remaining -= 1;
        let value = match &self.nodes[id].value {
            Value::Boolean(value) => Scalar::Boolean(*value),
            Value::Integer(number) => Scalar::Number(*number),
            Value::Text(text) => Scalar::Text(text),
            Value::Member(member) => Scalar::Text(member),
            Value::Field(_, path) if path == "TaskResult.payload.outcome" => {
                Scalar::Text(self.outcome.member_name())
            }
            Value::Field(_, path) if path == "TaskResult.sequence" => self
                .event
                .sequence
                .and_then(|sequence| u64::try_from(sequence.get()).ok())
                .map_or(Scalar::Unknown, Scalar::Number),
            Value::Call("content.text", arguments)
                if self.nodes[arguments[0]].path.as_deref()
                    == Some("TaskResult.payload.output") =>
            {
                // The task wire carries JSON, not a verified UTF-8 text object.
                Scalar::Unknown
            }
            Value::Not(child) => self
                .boolean(*child)?
                .map_or(Scalar::Unknown, |b| Scalar::Boolean(!b)),
            Value::Binary(operator, left, right) => self.binary(*operator, *left, *right)?,
            Value::Collection(kind, source, slot, body) if *kind != Collection::Map => {
                self.quantify(*kind, *source, *slot, *body)?
            }
            _ => return Err(EvaluationError::CapabilityGap),
        };
        self.values[id] = Some(value);
        Ok(value)
    }

    /// Stop at a decisive operand, even if the earlier operand was unknown.
    fn binary(
        &mut self,
        op: Binary,
        left: usize,
        right: usize,
    ) -> Result<Scalar<'a>, EvaluationError> {
        if matches!(op, Binary::And | Binary::Or) {
            let decisive = op == Binary::Or;
            let first = self.boolean(left)?;
            if first == Some(decisive) {
                return Ok(Scalar::Boolean(decisive));
            }
            let second = self.boolean(right)?;
            return Ok(if second == Some(decisive) {
                Scalar::Boolean(decisive)
            } else if first.is_some() && second.is_some() {
                Scalar::Boolean(!decisive)
            } else {
                Scalar::Unknown
            });
        }
        let (a, b) = (self.resolve(left)?, self.resolve(right)?);
        if a == Scalar::Unknown || b == Scalar::Unknown {
            return Ok(Scalar::Unknown);
        }
        Ok(Scalar::Boolean(match (op, a, b) {
            (Binary::Equal, _, _) => a == b,
            (Binary::Different, _, _) => a != b,
            (Binary::Less, Scalar::Number(x), Scalar::Number(y)) => x < y,
            (Binary::LessEqual, Scalar::Number(x), Scalar::Number(y)) => x <= y,
            (Binary::Greater, Scalar::Number(x), Scalar::Number(y)) => x > y,
            (Binary::GreaterEqual, Scalar::Number(x), Scalar::Number(y)) => x >= y,
            _ => return Err(EvaluationError::CapabilityGap),
        }))
    }

    /// The only locally bound collection is the independent input or a
    /// slot-preserving projection of it. Event queries require Core.
    fn quantify(
        &mut self,
        kind: Collection,
        source: usize,
        slot: usize,
        body: usize,
    ) -> Result<Scalar<'a>, EvaluationError> {
        let input = self.input.ok_or(EvaluationError::CapabilityGap)?;
        let mut base = source;
        while let Value::Collection(Collection::Map, inner, _, _) = self.nodes[base].value {
            base = inner;
        }
        if !matches!(self.nodes[base].value, Value::Parameter) {
            return Err(EvaluationError::CapabilityGap);
        }
        let decisive = kind == Collection::Exists;
        let mut unknown = !input.complete;
        for item in input.items {
            if self.remaining == 0 {
                return Ok(Scalar::Unknown);
            }
            self.remaining -= 1;
            let value = self.project(source, item.map_or(Scalar::Unknown, Scalar::Text))?;
            self.bind(slot, body, value);
            match self.boolean(body)? {
                Some(value) if value == decisive => return Ok(Scalar::Boolean(decisive)),
                None => unknown = true,
                _ => {}
            }
        }
        Ok(if unknown {
            Scalar::Unknown
        } else {
            Scalar::Boolean(!decisive)
        })
    }

    /// Materialize only the projected slot needed by the current quantifier.
    fn project(&mut self, source: usize, value: Scalar<'a>) -> Result<Scalar<'a>, EvaluationError> {
        if let Value::Collection(Collection::Map, inner, slot, body) = self.nodes[source].value {
            let mapped = self.project(inner, value)?;
            self.bind(slot, body, mapped);
            self.resolve(body)
        } else {
            Ok(value)
        }
    }

    /// The compiler emits a binding before its body. A body that refers only
    /// to an outer binding can precede the slot and needs no invalidation.
    fn bind(&mut self, slot: usize, body: usize, value: Scalar<'a>) {
        if body > slot {
            self.values[slot + 1..=body].fill(None);
        }
        self.values[slot] = Some(value);
    }
}
