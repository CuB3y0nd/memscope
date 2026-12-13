//! Requests and frozen judgments for the supported recall predicate.

use memscope_protocol::RecallHit;
use serde::{Deserialize, Serialize};

use super::{Collection, EvaluationError, Node, Value};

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

/// Resolve the direct recall projection supported by this evaluator.
///
/// Follow the checked operand and its lexical binding. A string literal or
/// another collection is not evidence of what this retrieval returned.
pub(super) fn recall_texts<'a>(
    nodes: &[Node],
    expression: usize,
    hits: &'a [RecallHit],
) -> Result<&'a [RecallHit], EvaluationError> {
    let Value::Collection {
        kind: Collection::Map,
        source,
        slot,
        body,
    } = nodes[expression].value
    else {
        return Err(EvaluationError::CapabilityGap);
    };
    let Value::Call("content.text", arguments) = &nodes[body].value else {
        return Err(EvaluationError::CapabilityGap);
    };
    let Value::Field(memory, content) = &nodes[arguments[0]].value else {
        return Err(EvaluationError::CapabilityGap);
    };
    let path_matches = matches!(
        &nodes[*memory].value,
        Value::Field(origin, path)
            if *origin == slot && path == "Retrieval.payload.hits[].memory"
    );
    if content != "Retrieval.payload.hits[].memory.content"
        || nodes[source].path.as_deref() != Some("Retrieval.payload.hits[]")
        || !path_matches
    {
        return Err(EvaluationError::CapabilityGap);
    }
    Ok(hits)
}
