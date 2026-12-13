//! Requests and frozen judgments for the supported recall predicate.

use memscope_protocol::RecallHit;
use serde::{Deserialize, Serialize};

use super::{Collection, CompiledRule, EvaluationError, Node, Value};

/// Arguments of a demanded semantic predicate, in checked source order.
///
/// The caller owns the surrounding subject, rule revision, authorization,
/// and evaluation method. A request does not imply a passing check.
#[derive(Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SatisfactionRequest {
    /// Local declaration selected by the checked expression.
    pub criterion_name: String,
    /// Exact criterion text from the compiled MemSpec source.
    pub criterion: String,
    /// Text from the complete recall response, in original slot order.
    pub actual: Vec<String>,
    /// Independently supplied complete input, in original slot order.
    pub evidence: Vec<String>,
}

/// A matching judgment whose authority was established by the caller.
///
/// An offline fixture can supply a worked expectation. The production host
/// must establish approval and proof strength before providing a judgment.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SatisfactionJudgment {
    /// Exact criterion and frozen argument values that were assessed.
    pub request: SatisfactionRequest,
    /// Independently decided truth, or unknown.
    pub holds: Option<bool>,
}

impl CompiledRule {
    /// Check the static shape supported by one independent recall review.
    ///
    /// The compiled declaration must request exactly one semantic predicate
    /// using original recall text, its parameter, and a local criterion.
    /// Guards and clauses may combine this predicate with literal scalars.
    /// This checks resolver capability only. It establishes no authority.
    #[must_use]
    pub fn supports_recall_satisfaction(&self) -> bool {
        if self.subject != "Retrieval"
            || !self
                .primitives()
                .all(|name| matches!(name, "content.text" | "semantic.satisfies"))
        {
            return false;
        }
        let mut predicates =
            self.nodes
                .iter()
                .enumerate()
                .filter_map(|(id, node)| match &node.value {
                    Value::Call("semantic.satisfies", args) => Some((id, args.as_slice())),
                    _ => None,
                });
        let Some((id, &[actual, evidence, criterion])) = predicates.next() else {
            return false;
        };
        predicates.next().is_none()
            && maps_recall_text(&self.nodes, actual)
            && matches!(self.nodes[evidence].value, Value::Parameter)
            && matches!(self.nodes[criterion].value, Value::Criterion(..))
            && self.supports_recall_clauses(id)
    }

    /// Check all clause paths without expanding shared or short-circuited nodes.
    fn supports_recall_clauses(&self, predicate: usize) -> bool {
        // Compilation appends parent expressions after their operands.
        let mut supported = Vec::with_capacity(self.nodes.len());
        for (id, node) in self.nodes.iter().enumerate() {
            supported.push(match &node.value {
                Value::Boolean(_) | Value::Integer(_) | Value::Text(_) | Value::Member(_) => true,
                Value::Not(child) => supported[*child],
                Value::Binary(_, left, right) => supported[*left] && supported[*right],
                _ => id == predicate,
            });
        }
        self.when
            .into_iter()
            .chain(self.requirements.iter().copied())
            .all(|id| supported[id])
    }
}

/// Resolve the direct recall projection supported by this evaluator.
///
/// Follow the checked operand and its lexical binding. A string literal or
/// another collection is not evidence of what this retrieval returned.
pub(super) fn recall_texts<'a>(
    nodes: &[Node],
    expression: usize,
    hits: &'a [RecallHit],
) -> Result<&'a [RecallHit], EvaluationError> {
    if maps_recall_text(nodes, expression) {
        Ok(hits)
    } else {
        Err(EvaluationError::CapabilityGap)
    }
}

/// Recognize a projection over the original retrieval's exact text fields.
fn maps_recall_text(nodes: &[Node], expression: usize) -> bool {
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
    let path_matches = matches!(
        &nodes[*memory].value,
        Value::Field(origin, path)
            if *origin == slot && path == "Retrieval.payload.hits[].memory"
    );
    content == "Retrieval.payload.hits[].memory.content"
        && nodes[source].path.as_deref() == Some("Retrieval.payload.hits[]")
        && path_matches
}
