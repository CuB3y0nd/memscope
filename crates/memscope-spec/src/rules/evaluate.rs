//! Evaluate typed clauses over frozen observations and independent judgments.

use memscope_protocol::{
    CheckOutcome, EventRef, MutationKind, Observation, ObservationEvent, TaskOutcome,
};
use serde::{Deserialize, Serialize};
use thiserror::Error;

use super::semantic::{
    MutationCollection, maps_context_text, maps_recall_text, maps_snapshot_text,
    mutation_collection, mutation_content, mutation_input,
};
use super::{
    Binary, Collection, CompiledRule, Node, SemanticJudgment, SemanticRequest, SemanticText, Value,
};

/// Shared across one local evaluation, including nested projections.
const MAX_EVALUATION_STEPS: usize = 10_000;

/// Bound the amount of private text copied into pending evaluation requests.
const MAX_SEMANTIC_BYTES: usize = 64 * 1024;

/// A local decision that explains why evaluation stopped. Node numbers belong
/// to this particular compiled rule and never grant read access.
#[derive(Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EvaluationStep {
    /// Original zero-based input slot that decided an ordered quantifier.
    Witness {
        /// The quantifier's lexical binding.
        binding: usize,
        /// Original input position, including prior missing values.
        position: usize,
        /// Truth of the decisive predicate.
        value: bool,
        /// Remaining supplied slots skipped after reaching this decision.
        skipped: usize,
    },
    /// Right operand skipped because the left already determined the result.
    SkippedOperand(usize),
    /// No steps remained to evaluate the demanded expression or next slot.
    BudgetExhausted,
    /// This predicate was outside the admitted independent review batch.
    UnreviewedPredicate,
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
    /// Truth of each evaluated requirement in declaration order.
    pub requirements: Vec<Option<bool>>,
    /// Whether evaluation actually resolved the producer sequence field.
    pub sequence_read: bool,
    /// Decisions in evaluation order. A skipped expression has no result.
    pub steps: Vec<EvaluationStep>,
    /// Complete semantic requests for which no independent judgment was supplied.
    pub semantic_requests: Vec<SemanticRequest>,
}

/// A mismatch between the observation and the selected rule.
#[derive(Debug, Error)]
pub enum EvaluationError {
    /// The observation's variant does not match the declared subject.
    #[error("the selected observation does not match the rule subject")]
    SubjectMismatch,
    /// The selected expression requires evidence or an evaluator unavailable locally.
    #[error("CAPABILITY_GAP: outside the available observation and evidence profile")]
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

/// Verified operands for the exact result of the selected confirmed write.
#[derive(Clone, Copy)]
pub struct MutationEvidence<'a> {
    /// Text of the immutable memory version created by this event.
    pub claim: &'a str,
    /// Authorized, ordered input slots of that result.
    pub inputs: TextSlots<'a>,
}

/// Authorized inputs for one pure evaluation over the original observation.
#[derive(Default)]
pub struct EvaluationContext<'a> {
    /// Registered source and its actual subject. An unavailable subject is unknown.
    pub subject: Option<(&'a str, &'a Observation)>,
    /// Independently approved reference bound to this exact subject.
    pub reference: Option<TextSlots<'a>>,
    /// Authorized member bodies of the exact registered state anchor.
    pub snapshot: Option<(&'a EventRef, TextSlots<'a>)>,
    /// Verified injected text slots for the exact selected client invocation.
    pub memory_context: Option<TextSlots<'a>>,
    /// Exact write and direct inputs, resolved independently by the host.
    pub mutation: Option<MutationEvidence<'a>>,
    /// Independently established coverage of the entire native recall response.
    pub recall_complete: bool,
    /// The host verified a nontrivial fact supply obligation for the reference.
    /// Only then can a complete empty actual premise decide absence locally.
    pub fact_supply_verified: bool,
    /// End a fixed review batch with unknown for any unadmitted predicate.
    pub frozen_requests: bool,
    /// Independently verified judgments for this rule, subject and reference.
    pub judgments: &'a [SemanticJudgment],
}

impl CompiledRule {
    /// Conservative static warning about the standalone evaluator. This never
    /// implies that Core has granted access or can satisfy the dependency.
    #[must_use]
    pub fn requires_resolver(&self) -> bool {
        self.subject != "TaskResult"
            || self.parameter.is_some()
            || self.nodes.iter().any(|node| match &node.value {
                Value::Call(..) => true,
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

    /// Apply the same rule evaluator to a frozen, authorized observation.
    ///
    /// A complete semantic predicate without a verified judgment becomes a
    /// pending request. Incomplete evidence remains unknown. The evaluator
    /// never reads the Journal, Target, or a model.
    ///
    /// # Errors
    /// Rejects mismatching subjects and expressions without a local resolver.
    pub fn evaluate(&self, context: EvaluationContext<'_>) -> Result<Evaluation, EvaluationError> {
        let Some((source_id, event)) = context.subject else {
            return Ok(Evaluation {
                outcome: CheckOutcome::Inconclusive,
                evidence: None,
                evaluated_requirements: 0,
                requirements: Vec::new(),
                sequence_read: false,
                steps: Vec::new(),
                semantic_requests: Vec::new(),
            });
        };
        let outcome = match (self.subject, &event.payload) {
            ("TaskResult", ObservationEvent::TaskResult { outcome, .. }) => Some(*outcome),
            ("Retrieval", ObservationEvent::Retrieval { .. })
            | ("ContextUse", ObservationEvent::ContextUse { .. })
            | ("Mutation", ObservationEvent::Mutation { .. })
            | ("StateObserved", ObservationEvent::StateObserved { .. }) => None,
            ("TaskResult" | "Retrieval" | "StateObserved" | "ContextUse" | "Mutation", _) => {
                return Err(EvaluationError::SubjectMismatch);
            }
            _ => return Err(EvaluationError::CapabilityGap),
        };
        let mut result = Evaluation {
            outcome: CheckOutcome::NotApplicable,
            evidence: Some(EventRef {
                source_id: source_id.to_owned(),
                event_id: event.event_id.clone(),
            }),
            evaluated_requirements: 0,
            requirements: Vec::new(),
            sequence_read: false,
            steps: Vec::new(),
            semantic_requests: Vec::new(),
        };
        let mut evaluation = RuleEvaluation {
            outcome,
            event,
            input: context.reference,
            snapshot: context
                .snapshot
                .filter(|(anchor, _)| {
                    anchor.source_id == source_id && anchor.event_id == event.event_id
                })
                .map(|(_, texts)| texts),
            memory_context: context.memory_context,
            mutation: context.mutation,
            nodes: &self.nodes,
            values: vec![None; self.nodes.len()],
            remaining: MAX_EVALUATION_STEPS,
            steps: &mut result.steps,
            sequence_read: &mut result.sequence_read,
            recall_complete: context.recall_complete,
            fact_supply_verified: context.fact_supply_verified,
            judgments: context.judgments,
            frozen_requests: context.frozen_requests,
            semantic_requests: &mut result.semantic_requests,
            semantic_bytes: MAX_SEMANTIC_BYTES,
        };
        if let Some(when) = self.when {
            match evaluation.boolean(when)? {
                Some(true) => {}
                Some(false) => {
                    result.semantic_requests.clear();
                    return Ok(result);
                }
                None => {
                    result.outcome = CheckOutcome::Inconclusive;
                    return Ok(result);
                }
            }
        }
        result.outcome = CheckOutcome::Satisfied;
        for &requirement in &self.requirements {
            result.evaluated_requirements += 1;
            let decision = evaluation.boolean(requirement)?;
            result.requirements.push(decision);
            match decision {
                Some(false) => {
                    result.outcome = CheckOutcome::Violated;
                    break;
                }
                None => result.outcome = CheckOutcome::Inconclusive,
                Some(true) => {}
            }
        }
        if result.outcome != CheckOutcome::Inconclusive {
            result.semantic_requests.clear();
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
    /// The confirmed change of the selected mutation.
    MutationChange,
    /// The actual after slot of that change.
    MutationMemory,
}

/// One bounded evaluation of an immutable subject. Memoized expressions belong
/// to their lexical scope, so separate slots never reuse a previous decision.
struct RuleEvaluation<'a, 'trace> {
    /// Trace of decisive witnesses and skipped work.
    steps: &'trace mut Vec<EvaluationStep>,
    /// Recording an actual field read distinguishes it from a skipped expression.
    sequence_read: &'trace mut bool,
    /// The actual task event at the selected boundary.
    event: &'a Observation,
    /// The selected subject's termination.
    outcome: Option<TaskOutcome>,
    /// Coverage established independently of the returned hit count.
    recall_complete: bool,
    /// Verified applicability needed for deterministic empty-premise failure.
    fact_supply_verified: bool,
    /// Independently authorized decisions for this exact evaluation.
    judgments: &'a [SemanticJudgment],
    /// Whether review is finalized for the admitted batch.
    frozen_requests: bool,
    /// Requests for external evaluation, emitted only when demanded.
    semantic_requests: &'trace mut Vec<SemanticRequest>,
    /// Remaining cumulative budget for materializing private request text.
    semantic_bytes: usize,
    /// Supplied independent collection, if bound.
    input: Option<TextSlots<'a>>,
    /// Member bytes supplied for the actual snapshot anchor.
    snapshot: Option<TextSlots<'a>>,
    /// Verified injection slots supplied by the host for this invocation.
    memory_context: Option<TextSlots<'a>>,
    /// Frozen body and direct inputs from the selected write.
    mutation: Option<MutationEvidence<'a>>,
    /// Acyclic expressions in dependency order.
    nodes: &'a [Node],
    /// Values already demanded by this branch, indexed by expression.
    values: Vec<Option<Scalar<'a>>>,
    /// One shared step budget across clauses and nested scans.
    remaining: usize,
}

impl<'a> RuleEvaluation<'a, '_> {
    /// Charge the same budget for each newly evaluated expression and each slot.
    fn charge(&mut self) -> bool {
        if self.remaining > 0 {
            self.remaining -= 1;
            true
        } else {
            if self.steps.last() != Some(&EvaluationStep::BudgetExhausted) {
                self.steps.push(EvaluationStep::BudgetExhausted);
            }
            false
        }
    }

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
        if !self.charge() {
            return Ok(Scalar::Unknown);
        }
        let prior_requests = self.semantic_requests.len();
        let value = match &self.nodes[id].value {
            Value::Boolean(value) => Scalar::Boolean(*value),
            Value::Integer(number) => Scalar::Number(*number),
            Value::Text(text) => Scalar::Text(text),
            Value::Member(member) => Scalar::Text(member),
            Value::Field(_, path) if path == "TaskResult.payload.outcome" => Scalar::Text(
                self.outcome
                    .ok_or(EvaluationError::CapabilityGap)?
                    .member_name(),
            ),
            Value::Field(_, path) if path == "TaskResult.sequence" => {
                *self.sequence_read = true;
                self.event
                    .sequence
                    .and_then(|sequence| u64::try_from(sequence.get()).ok())
                    .map_or(Scalar::Unknown, Scalar::Number)
            }
            Value::Call("content.text", arguments)
                if self.nodes[arguments[0]].path.as_deref()
                    == Some("TaskResult.payload.output") =>
            {
                match &self.event.payload {
                    ObservationEvent::TaskResult {
                        output: Some(output),
                        ..
                    } => output.as_str().map_or(Scalar::Unknown, Scalar::Text),
                    _ => Scalar::Unknown,
                }
            }
            Value::Call("content.text", arguments) => {
                let slot = mutation_content(self.nodes, arguments[0])
                    .ok_or(EvaluationError::CapabilityGap)?;
                match (self.resolve(slot)?, self.mutation.as_ref()) {
                    (Scalar::MutationMemory, Some(evidence)) => Scalar::Text(evidence.claim),
                    _ => Scalar::Unknown,
                }
            }
            Value::Call("semantic.entails", args) => self.entailment(args)?,
            Value::Call("semantic.satisfies", args) => self.satisfaction(args)?,
            Value::Not(child) => self
                .boolean(*child)?
                .map_or(Scalar::Unknown, |b| Scalar::Boolean(!b)),
            Value::Binary(operator, left, right) => self.binary(*operator, *left, *right)?,
            Value::Collection {
                kind,
                source,
                slot,
                body,
            } if *kind != Collection::Map => self.quantify(*kind, *source, *slot, *body)?,
            _ => return Err(EvaluationError::CapabilityGap),
        };
        if value != Scalar::Unknown {
            // A decisive expression needs no judgments from paths explored
            // while establishing it. Unresolved nodes can be demanded again.
            self.semantic_requests.truncate(prior_requests);
            self.values[id] = Some(value);
        }
        Ok(value)
    }

    /// Resolve the fixed fact-support predicate without a criterion lookup.
    fn entailment(&mut self, args: &[usize]) -> Result<Scalar<'a>, EvaluationError> {
        let (Some(premises), Scalar::Text(claim)) =
            (self.semantic_text(args[0])?, self.resolve(args[1])?)
        else {
            return Ok(Scalar::Unknown);
        };
        if claim.trim().is_empty() {
            return Ok(Scalar::Unknown);
        }
        if premises.is_empty() {
            return Ok(if self.fact_supply_verified {
                Scalar::Boolean(false)
            } else {
                Scalar::Unknown
            });
        }
        Ok(self.semantic(SemanticRequest::Entails {
            premises,
            claim: claim.to_owned(),
        }))
    }

    /// Bind a fixed criterion to its actual and independently approved operands.
    fn satisfaction(&mut self, args: &[usize]) -> Result<Scalar<'a>, EvaluationError> {
        let (Value::Parameter, Value::Criterion(name, criterion)) =
            (&self.nodes[args[1]].value, &self.nodes[args[2]].value)
        else {
            return Err(EvaluationError::CapabilityGap);
        };
        let Some(input) = self.input.filter(|input| input.complete) else {
            return Ok(Scalar::Unknown);
        };
        let Some(evidence) = input.items.iter().copied().collect::<Option<Vec<_>>>() else {
            return Ok(Scalar::Unknown);
        };
        let Some(actual) = self.semantic_text(args[0])? else {
            return Ok(Scalar::Unknown);
        };
        Ok(self.semantic(SemanticRequest::Satisfies {
            actual,
            evidence: evidence.into_iter().map(str::to_owned).collect(),
            criterion_name: name.clone(),
            criterion: criterion.to_string(),
        }))
    }

    /// Preserve original text and recall slots. Partial recall never forms
    /// a complete premise, even when every currently visible hit has text.
    fn semantic_text(&mut self, id: usize) -> Result<Option<SemanticText>, EvaluationError> {
        if !self.nodes[id].ty.is_text_collection() {
            return Ok(match self.resolve(id)? {
                Scalar::Text(text) => Some(SemanticText::Text(text.to_owned())),
                _ => None,
            });
        }
        if maps_snapshot_text(self.nodes, id) {
            return Ok(self.collection_text(self.snapshot));
        }
        if maps_context_text(self.nodes, id) {
            return Ok(self.collection_text(self.memory_context));
        }
        if let Some(slot) = mutation_input(self.nodes, id) {
            if self.resolve(slot)? != Scalar::MutationMemory {
                return Ok(None);
            }
            return Ok(self.collection_text(self.mutation.as_ref().map(|item| item.inputs)));
        }
        if !maps_recall_text(self.nodes, id) {
            return Err(EvaluationError::CapabilityGap);
        }
        let ObservationEvent::Retrieval { hits, .. } = &self.event.payload else {
            return Err(EvaluationError::CapabilityGap);
        };
        if !self.recall_complete {
            return Ok(None);
        }
        let Some(steps) = self.remaining.checked_sub(hits.len()) else {
            self.steps.push(EvaluationStep::BudgetExhausted);
            return Ok(None);
        };
        self.remaining = steps;
        Ok(Some(SemanticText::Collection(
            hits.iter().map(|hit| hit.text.clone()).collect(),
        )))
    }

    /// Resolve a complete collected premise within the evaluation budgets.
    fn collection_text(&mut self, slots: Option<TextSlots<'_>>) -> Option<SemanticText> {
        let slots = slots.filter(|slots| slots.complete)?;
        let bytes = slots
            .items
            .iter()
            .copied()
            .try_fold(0_usize, |total, text| total.checked_add(text?.len()))?;
        let Some(remaining) = self
            .remaining
            .checked_sub(slots.items.len())
            .filter(|_| bytes <= MAX_SEMANTIC_BYTES)
        else {
            self.steps.push(EvaluationStep::BudgetExhausted);
            return None;
        };
        self.remaining = remaining;
        slots
            .items
            .iter()
            .map(|text| text.map(str::to_owned))
            .collect::<Option<Vec<_>>>()
            .map(SemanticText::Collection)
    }

    /// Consume only authorized exact matches or expose a bounded independent demand.
    fn semantic(&mut self, request: SemanticRequest) -> Scalar<'a> {
        let mut matching = self
            .judgments
            .iter()
            .filter(|judgment| judgment.request == request);
        if let Some(judgment) = matching.next() {
            let holds = judgment.holds;
            return if matching.all(|other| other.holds == holds) {
                holds.map_or(Scalar::Unknown, Scalar::Boolean)
            } else {
                Scalar::Unknown
            };
        }
        if self.frozen_requests {
            if !self.steps.contains(&EvaluationStep::UnreviewedPredicate) {
                self.steps.push(EvaluationStep::UnreviewedPredicate);
            }
            return Scalar::Unknown;
        }
        if !self.semantic_requests.contains(&request) {
            let Some(remaining) = self.semantic_bytes.checked_sub(request.text_bytes()) else {
                self.steps.push(EvaluationStep::BudgetExhausted);
                return Scalar::Unknown;
            };
            self.semantic_bytes = remaining;
            self.semantic_requests.push(request);
        }
        Scalar::Unknown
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
                self.steps.push(EvaluationStep::SkippedOperand(right));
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

    /// Quantify authorized independent inputs or projected snapshot bodies.
    /// A known witness can decide the rule even if other slots are unavailable.
    fn quantify(
        &mut self,
        kind: Collection,
        source: usize,
        slot: usize,
        body: usize,
    ) -> Result<Scalar<'a>, EvaluationError> {
        let mut base = source;
        while let Value::Collection {
            kind: Collection::Map,
            source: inner,
            ..
        } = self.nodes[base].value
        {
            if maps_snapshot_text(self.nodes, base) {
                break;
            }
            base = inner;
        }
        if let Some(collection) = mutation_collection(self.nodes, base) {
            let item = match collection {
                MutationCollection::Changes => Some(Scalar::MutationChange),
                MutationCollection::After(parent) => {
                    if self.resolve(parent)? != Scalar::MutationChange {
                        return Ok(Scalar::Unknown);
                    }
                    matches!(
                        self.event.payload,
                        ObservationEvent::Mutation {
                            change: MutationKind::Write,
                            ..
                        }
                    )
                    .then_some(Scalar::MutationMemory)
                }
            };
            return self.reduce(kind, source, slot, body, base, true, item.into_iter());
        }
        let input = if maps_snapshot_text(self.nodes, base) {
            self.snapshot
        } else if matches!(self.nodes[base].value, Value::Parameter) {
            self.input
        } else {
            return Err(EvaluationError::CapabilityGap);
        };
        let Some(input) = input else {
            return Ok(Scalar::Unknown);
        };
        self.reduce(
            kind,
            source,
            slot,
            body,
            base,
            input.complete,
            input
                .items
                .iter()
                .map(|item| item.map_or(Scalar::Unknown, Scalar::Text)),
        )
    }

    /// Reduce a resolved collection with the original slot positions.
    #[expect(
        clippy::too_many_arguments,
        reason = "the checked quantifier and its base remain explicit"
    )]
    fn reduce(
        &mut self,
        kind: Collection,
        source: usize,
        slot: usize,
        body: usize,
        base: usize,
        complete: bool,
        input: impl ExactSizeIterator<Item = Scalar<'a>>,
    ) -> Result<Scalar<'a>, EvaluationError> {
        let decisive = kind == Collection::Exists;
        let mut unknown = !complete;
        let count = input.len();
        for (position, item) in input.enumerate() {
            if !self.charge() {
                return Ok(Scalar::Unknown);
            }
            let value = self.project(source, base, item)?;
            self.bind(slot, body, value);
            match self.boolean(body)? {
                Some(value) if value == decisive => {
                    self.steps.push(EvaluationStep::Witness {
                        binding: slot,
                        position,
                        value,
                        skipped: count - position - 1,
                    });
                    return Ok(Scalar::Boolean(decisive));
                }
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
    fn project(
        &mut self,
        source: usize,
        base: usize,
        value: Scalar<'a>,
    ) -> Result<Scalar<'a>, EvaluationError> {
        if source == base {
            return Ok(value);
        }
        if let Value::Collection {
            kind: Collection::Map,
            source: inner,
            slot,
            body,
        } = self.nodes[source].value
        {
            let mapped = self.project(inner, base, value)?;
            self.bind(slot, body, mapped);
            self.resolve(body)
        } else {
            Err(EvaluationError::CapabilityGap)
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
