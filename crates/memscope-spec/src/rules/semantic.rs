//! Typed semantic predicates and static admission for local observation resolvers.

use super::{Collection, CompiledRule, Node, Value};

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
            "TaskResult" | "Retrieval" | "StateObserved" | "ContextUse"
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
                }
                Value::Call("semantic.entails", args) => {
                    actual_text(&self.nodes, args[0])
                        && matches!(self.nodes[args[1]].value, Value::Element(_))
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
