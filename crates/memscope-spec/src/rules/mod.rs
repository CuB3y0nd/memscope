//! Compile a self-contained specification without reading its evaluation inputs.

mod compile;
mod evaluate;
mod signatures;
mod types;

use std::collections::BTreeSet;

use memscope_protocol::TaskOutcome;

pub use compile::compile_source;
pub use evaluate::{CheckOutcome, Evaluation, EvaluationError};
use types::Type;

/// Versions required to interpret a checked file. None grants access to evidence.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CompileEnvironment {
    /// Grammar and type checking semantics.
    pub language: &'static str,
    /// Fixed observation view, independent of the ingest wire version.
    pub observation_types: u32,
    /// Closed primitive signatures and semantics.
    pub primitives: u32,
}

/// One statically checked declaration. Its identity within the file is a name,
/// not an approved binding. Core must authorize the actual subject separately.
#[derive(Debug)]
pub struct CompiledRule {
    /// Spelling in the source file.
    name: String,
    /// Narrowed event variant.
    subject: &'static str,
    /// Only `Collection<String>` is legal for a declared independent input.
    parameter: Option<String>,
    /// Environment used to resolve this file.
    environment: CompileEnvironment,
    /// Static task path and narrowed variant of each event lookup.
    event_queries: BTreeSet<(String, &'static str)>,
    /// SHA-256 over the exact original file bytes, including comments and original line endings.
    source_digest: [u8; 32],
    /// Conservative dependencies from all branches, including lazy expressions.
    primitives: BTreeSet<&'static str>,
    /// Field selections, including fields selected through a local alias.
    fields: BTreeSet<String>,
    /// Shared subexpressions. Lazy bindings reuse a node without cloning a subtree.
    nodes: Vec<Node>,
    /// Optional Boolean guard.
    when: Option<usize>,
    /// Conjoined clauses in declaration order.
    requirements: Vec<usize>,
}

impl CompiledRule {
    /// Return the versioned static environment used for this exact source.
    #[must_use]
    pub fn environment(&self) -> CompileEnvironment {
        self.environment
    }

    /// Iterate distinct run paths and event kinds read by event queries.
    pub fn event_queries(&self) -> impl Iterator<Item = (&str, &'static str)> {
        self.event_queries
            .iter()
            .map(|(path, kind)| (path.as_str(), *kind))
    }

    /// Return the declared name within this specification.
    #[must_use]
    pub fn name(&self) -> &str {
        &self.name
    }

    /// Return the event type required by this declaration.
    #[must_use]
    pub fn subject(&self) -> &'static str {
        self.subject
    }

    /// Return the exact input name to bind to an independently approved text collection.
    #[must_use]
    pub fn parameter(&self) -> Option<&str> {
        self.parameter.as_deref()
    }

    /// SHA-256 of the original file. A digest carries no approval or read authority.
    #[must_use]
    pub fn source_digest(&self) -> &[u8; 32] {
        &self.source_digest
    }

    /// Iterate over distinct registered primitives in stable order.
    pub fn primitives(&self) -> impl Iterator<Item = &'static str> + '_ {
        self.primitives.iter().copied()
    }

    /// Iterate over the conservative typed field dependencies of this declaration.
    pub fn fields(&self) -> impl Iterator<Item = &str> {
        self.fields.iter().map(String::as_str)
    }
}

/// One checked expression in the rule. Local aliases reuse previously checked nodes.
#[derive(Debug)]
struct Node {
    /// Static type before any runtime availability checks.
    ty: Type,
    /// Depth including referenced bindings, bounded before execution.
    depth: usize,
    /// Local computation or a required resolver capability.
    value: Value,
}

/// Operations supported by the pure task-outcome evaluator. All other valid
/// expressions require a resolver and must never be treated as a passing rule.
#[derive(Debug)]
enum Value {
    /// Literal Boolean.
    Boolean(bool),
    /// Closed observation variant used for event query narrowing.
    EventKind(&'static str),
    /// Fixed outcome comparison value.
    Outcome(TaskOutcome),
    /// Outcome on the selected task result.
    ObservedOutcome,
    /// Negated Boolean node.
    Not(usize),
    /// Two same-typed operands and their checked operator.
    Binary(Binary, usize, usize),
    /// A rooted field dependency, retaining collection slots across projections.
    Path(String),
    /// Requires a capability outside the local task-outcome evaluator.
    Unavailable,
}

/// Statically checked Boolean and equality operations.
#[derive(Debug)]
enum Binary {
    /// Left-to-right conjunction.
    And,
    /// Left-to-right disjunction.
    Or,
    /// Same-type equality.
    Equal,
    /// Same-type inequality.
    Different,
}

impl Value {
    /// Propagate a known field origin through a local alias, map or quantifier.
    fn projected(&self) -> Self {
        match self {
            Self::Path(path) => Self::Path(path.clone()),
            _ => Self::Unavailable,
        }
    }
}
