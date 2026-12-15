//! Compile a self-contained specification without reading its evaluation inputs.

mod compile;
mod evaluate;
mod semantic;
mod signatures;
mod types;

use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;

pub use compile::compile_source;
pub use evaluate::{
    Evaluation, EvaluationContext, EvaluationError, EvaluationStep, MutationEvidence, TextSlots,
};
pub use semantic::{SemanticJudgment, SemanticRequest, SemanticText};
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

impl CompileEnvironment {
    /// The single compiler contract supported by this build. Keep its initial
    /// versions until the first release and update the definitions in place.
    pub const CURRENT: Self = Self {
        language: "0.1",
        observation_types: memscope_protocol::OBSERVATION_TYPES_VERSION,
        primitives: 1,
    };
}

/// One statically checked declaration. Its identity within the file is a name,
/// not an approved binding. Core must authorize the actual subject separately.
#[derive(Debug)]
pub struct CompiledRule {
    /// Spelling in the source file.
    name: String,
    /// Extent of this declaration. Other declarations may have different grants.
    span: std::ops::Range<usize>,
    /// Extents of resolved criterion declarations, keyed by original byte position.
    criterion_spans: BTreeMap<usize, usize>,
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

    /// Locate this declaration in the exact source passed to the compiler.
    #[must_use]
    pub fn source_span(&self) -> std::ops::Range<usize> {
        self.span.clone()
    }

    /// Locate the criterion declarations this rule refers to, in source order.
    ///
    /// Each range may be used with the exact source passed to the compiler.
    /// Reusing one criterion in multiple expressions yields one range.
    pub fn criterion_source_spans(&self) -> impl Iterator<Item = std::ops::Range<usize>> + '_ {
        self.criterion_spans.iter().map(|(&start, &end)| start..end)
    }

    /// Human-authored criteria resolved by this declaration, in stable order.
    pub fn criteria(&self) -> impl Iterator<Item = &str> {
        self.nodes
            .iter()
            .filter_map(|node| match &node.value {
                Value::Criterion(_, text) => Some(text.as_ref()),
                _ => None,
            })
            .collect::<BTreeSet<_>>()
            .into_iter()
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
    /// Static origin for dependency and slot checks. Runtime identity stays in the operands.
    path: Option<String>,
}

/// Checked operands in a rule-local arena. A reference to a node preserves
/// identity even if another expression has the same static field path.
#[derive(Debug, PartialEq)]
enum Value {
    /// The single selected event.
    Subject,
    /// Independent text slots, supplied separately by the evaluator.
    Parameter,
    /// Literal Boolean.
    Boolean(bool),
    /// Decoded JSON string.
    Text(String),
    /// Magnitude. The node type determines signedness.
    Integer(u64),
    /// A fixed enum member. The node type identifies its family.
    Member(&'static str),
    /// Name and original criterion text shared across all references.
    Criterion(String, Arc<str>),
    /// Select a field from this particular parent, including a bound slot.
    Field(usize, String),
    /// Bound slot of a collection expression.
    Element(usize),
    /// Quantifier or projection with its lexical slot and checked body.
    Collection {
        /// Reduction or projection to perform.
        kind: Collection,
        /// Expression producing the ordered input.
        source: usize,
        /// Lexical binding receiving each input.
        slot: usize,
        /// Expression evaluated under that binding.
        body: usize,
    },
    /// Fixed primitive and argument nodes in signature order.
    Call(&'static str, Vec<usize>),
    /// Negated Boolean node.
    Not(usize),
    /// Two same-typed operands and their checked operator.
    Binary(Binary, usize, usize),
}

/// Collection operations preserve the order and identity of the original slots.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Collection {
    /// A false witness is decisive.
    All,
    /// A true witness is decisive.
    Exists,
    /// One output slot per input slot, including unavailable values.
    Map,
}

/// Checked binary operations. Ordering is limited to compatible ordered types.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Binary {
    /// Left-to-right conjunction.
    And,
    /// Left-to-right disjunction.
    Or,
    /// Same-type equality.
    Equal,
    /// Same-type inequality.
    Different,
    /// Strict lower comparison.
    Less,
    /// Inclusive lower comparison.
    LessEqual,
    /// Strict upper comparison.
    Greater,
    /// Inclusive upper comparison.
    GreaterEqual,
}
