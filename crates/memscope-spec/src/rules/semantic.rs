//! Typed semantic predicates and static admission for local observation resolvers.

use serde::{Deserialize, Serialize};

use super::{Collection, CompiledRule, Node, Value};

/// Complete authorized text, with collection positions preserved.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(untagged)]
pub enum SemanticText {
    /// One complete UTF-8 text.
    Text(String),
    /// Ordered text slots from one complete collection.
    Collection(Vec<String>),
}

impl SemanticText {
    /// Number of positions that a reviewer can cite.
    #[must_use]
    pub fn slots(&self) -> usize {
        match self {
            Self::Text(text) => usize::from(!text.is_empty()),
            Self::Collection(texts) => texts.len(),
        }
    }

    /// Whether a complete premise contains no information.
    pub(super) fn is_empty(&self) -> bool {
        match self {
            Self::Text(text) => text.is_empty(),
            Self::Collection(texts) => texts.is_empty(),
        }
    }

    /// Retained text bytes for this predicate's materialization budget.
    fn bytes(&self) -> usize {
        match self {
            Self::Text(text) => text.len(),
            Self::Collection(texts) => texts.iter().map(String::len).sum(),
        }
    }
}

/// Exact predicate awaiting independent evidence. The language performs no I/O.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SemanticRequest {
    /// Fixed fact support, including the claim's qualifications.
    Entails {
        /// Actual complete premises in their original representation.
        premises: SemanticText,
        /// One concrete fact to check.
        claim: String,
    },
    /// An approved criterion and its independently bound reference.
    Satisfies {
        /// Actual complete response being assessed.
        actual: SemanticText,
        /// The approved independent text slots.
        evidence: Vec<String>,
        /// Name of the criterion within the fixed declaration.
        criterion_name: String,
        /// Exact text of the declared criterion.
        criterion: String,
    },
}

impl SemanticRequest {
    /// Return the actual evidence whose positions a judgment can reference.
    #[must_use]
    pub fn actual(&self) -> &SemanticText {
        match self {
            Self::Entails { premises, .. } => premises,
            Self::Satisfies { actual, .. } => actual,
        }
    }

    /// Count predicate text, excluding the fixed dispatch envelope.
    pub(super) fn text_bytes(&self) -> usize {
        self.actual().bytes()
            + match self {
                Self::Entails { claim, .. } => claim.len(),
                Self::Satisfies {
                    evidence,
                    criterion_name,
                    criterion,
                    ..
                } => {
                    evidence.iter().map(String::len).sum::<usize>()
                        + criterion_name.len()
                        + criterion.len()
                }
            }
    }
}

/// A decision the host has independently verified for the exact predicate.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SemanticJudgment {
    /// Exact operand types, values, and applicable criterion.
    pub request: SemanticRequest,
    /// Verified support or violation. Null records unresolved evidence.
    pub holds: Option<bool>,
}

impl CompiledRule {
    /// Check that every potentially reached expression has a local resolver.
    ///
    /// Local task and retrieval rules share scalar evaluation. Retrieval may
    /// map original hit text, then check one or more facts in its approved
    /// reference. Static admission conveys no scope or evidence authority.
    #[must_use]
    pub fn supports_local_check(&self) -> bool {
        if !matches!(
            self.subject,
            "TaskResult" | "Retrieval" | "StateObserved" | "ContextUse" | "Mutation"
        ) {
            return false;
        }
        let mut scalars = Vec::with_capacity(self.nodes.len());
        let mut input_collections = Vec::with_capacity(self.nodes.len());
        let mut needs_review = Vec::with_capacity(self.nodes.len());
        for (index, node) in self.nodes.iter().enumerate() {
            let scalar = match &node.value {
                Value::Boolean(_)
                | Value::Integer(_)
                | Value::Text(_)
                | Value::Member(_)
                | Value::Element(_) => true,
                Value::Field(_, path) => matches!(
                    path.as_str(),
                    "TaskResult.payload.outcome" | "TaskResult.sequence"
                ),
                Value::Call("content.text", args) => {
                    self.nodes[args[0]].path.as_deref() == Some("TaskResult.payload.output")
                        || mutation_content(&self.nodes, args[0]).is_some()
                }
                Value::Call("semantic.entails", args) => {
                    (actual_text(&self.nodes, args[0])
                        && matches!(self.nodes[args[1]].value, Value::Element(_)))
                        || matches!(&self.nodes[args[1]].value, Value::Call("content.text", content)
                            if mutation_content(&self.nodes, content[0])
                                .is_some_and(|slot| mutation_input(&self.nodes, args[0]) == Some(slot)))
                }
                Value::Call("semantic.satisfies", args) => {
                    (self.subject == "TaskResult" || maps_snapshot_text(&self.nodes, args[0]))
                        && actual_text(&self.nodes, args[0])
                        && matches!(self.nodes[args[1]].value, Value::Parameter)
                        && matches!(self.nodes[args[2]].value, Value::Criterion(..))
                }
                Value::Not(child) => scalars[*child],
                Value::Binary(_, left, right) => scalars[*left] && scalars[*right],
                Value::Collection {
                    kind, source, body, ..
                } if *kind != Collection::Map => input_collections[*source] && scalars[*body],
                _ => false,
            };
            input_collections.push(match node.value {
                Value::Parameter => true,
                Value::Field(..) => mutation_collection(&self.nodes, index).is_some(),
                Value::Collection {
                    kind: Collection::Map,
                    source,
                    body,
                    ..
                } => {
                    maps_snapshot_text(&self.nodes, index)
                        || (input_collections[source] && scalars[body])
                }
                _ => false,
            });
            scalars.push(scalar);
            needs_review.push(match &node.value {
                Value::Call("semantic.entails" | "semantic.satisfies", _) => true,
                Value::Not(child) => needs_review[*child],
                Value::Binary(_, left, right) => needs_review[*left] || needs_review[*right],
                Value::Collection { source, body, .. } => {
                    needs_review[*source] || needs_review[*body]
                }
                _ => false,
            });
        }
        if self.when.is_some_and(|guard| needs_review[guard]) {
            return false;
        }
        self.when
            .into_iter()
            .chain(self.requirements.iter().copied())
            .all(|id| scalars[id])
    }
}

/// The two collections supported by the confirmed-write projection.
pub(super) enum MutationCollection {
    /// The actual mutation's single reported native change.
    Changes,
    /// The after slots of a particular bound change.
    After(usize),
}

/// Resolve the typed field view and retain the parent binding for after slots.
pub(super) fn mutation_collection(nodes: &[Node], id: usize) -> Option<MutationCollection> {
    let Value::Field(parent, _) = &nodes[id].value else {
        return None;
    };
    match nodes[id].path.as_deref()? {
        "Mutation.payload.changes[]" => Some(MutationCollection::Changes),
        "Mutation.payload.changes[].after[]" => Some(MutationCollection::After(*parent)),
        _ => None,
    }
}

/// Obtain the exact bound after slot owning the selected content.
pub(super) fn mutation_content(nodes: &[Node], id: usize) -> Option<usize> {
    let Value::Field(parent, _) = &nodes[id].value else {
        return None;
    };
    (nodes[id].path.as_deref() == Some("Mutation.payload.changes[].after[].content"))
        .then_some(*parent)
}

/// Obtain the actual after slot passed to the direct-input primitive.
pub(super) fn mutation_input(nodes: &[Node], id: usize) -> Option<usize> {
    let Value::Call("obs.inputs", args) = &nodes[id].value else {
        return None;
    };
    (nodes[args[0]].path.as_deref() == Some("Mutation.payload.changes[].after[]"))
        .then_some(args[0])
}

/// Determine whether the local evaluator can obtain this exact operand.
fn actual_text(nodes: &[Node], id: usize) -> bool {
    if nodes[id].ty.is_text_collection() {
        maps_recall_text(nodes, id) || maps_snapshot_text(nodes, id) || maps_context_text(nodes, id)
    } else {
        matches!(&nodes[id].value, Value::Call("content.text", args)
            if nodes[args[0]].path.as_deref() == Some("TaskResult.payload.output"))
    }
}

/// Recognize the actual injected fragments, excluding the full client request.
pub(super) fn maps_context_text(nodes: &[Node], expression: usize) -> bool {
    let Value::Collection {
        kind: Collection::Map,
        source,
        slot,
        body,
    } = nodes[expression].value
    else {
        return false;
    };
    let Value::Call("content.text", arguments) = &nodes[body].value else {
        return false;
    };
    nodes[source].path.as_deref() == Some("ContextUse.payload.memories[]")
        && matches!(&nodes[arguments[0]].value, Value::Field(origin, path)
            if *origin == slot && path == "ContextUse.payload.memories[].injected")
}

/// Recognize a projection over the original retrieval's exact text fields.
pub(super) fn maps_recall_text(nodes: &[Node], expression: usize) -> bool {
    let Value::Collection {
        kind: Collection::Map,
        source,
        slot,
        body,
    } = nodes[expression].value
    else {
        return false;
    };
    let Value::Call("content.text", arguments) = &nodes[body].value else {
        return false;
    };
    let Value::Field(memory, content) = &nodes[arguments[0]].value else {
        return false;
    };
    content == "Retrieval.payload.hits[].memory.content"
        && nodes[source].path.as_deref() == Some("Retrieval.payload.hits[]")
        && matches!(&nodes[*memory].value, Value::Field(origin, path)
                   if *origin == slot && path == "Retrieval.payload.hits[].memory")
}

/// Recognize the authorized state-anchor projection used by state rules.
pub(super) fn maps_snapshot_text(nodes: &[Node], expression: usize) -> bool {
    let Value::Collection {
        kind: Collection::Map,
        source,
        slot,
        body,
    } = nodes[expression].value
    else {
        return false;
    };
    let Value::Call("obs.memories", arguments) = &nodes[source].value else {
        return false;
    };
    let Value::Call("content.text", operands) = &nodes[body].value else {
        return false;
    };
    nodes[arguments[0]].path.as_deref() == Some("StateObserved.payload.snapshot")
        && matches!(&nodes[operands[0]].value, Value::Field(origin, path)
            if *origin == slot && path == "obs.memories(StateObserved.payload.snapshot)[].content")
}
