//! Compile and evaluate bounded rules over a single frozen observation.

mod compile;
mod evaluate;

use memscope_protocol::TaskOutcome;

pub(crate) use compile::compile_module;
pub use compile::{CompileError, compile_source};
pub use evaluate::{CheckOutcome, Evaluation, EvaluationError};

/// A typed declaration with Boolean applicability and ordered requirements.
///
/// This is a compiled rule only. Callers must establish the approved binding
/// and provide its authorized evidence before evaluating a formal check.
#[derive(Debug)]
pub struct CompiledRule {
    /// Stable rule name supplied by the module author.
    name: String,
    /// Applicability condition. Without one the observation is applicable.
    when: Option<Boolean>,
    /// Mandatory conditions, in module order.
    requirements: Vec<Boolean>,
}

impl CompiledRule {
    /// Return the declared name used to identify the rule within its module.
    #[must_use]
    pub fn name(&self) -> &str {
        &self.name
    }
}

/// An expression proven by the compiler to produce a Boolean.
#[derive(Debug)]
enum Boolean {
    /// Known literal.
    Literal(bool),
    /// Logical complement.
    Not(Box<Self>),
    /// Left-to-right conjunction.
    And(Box<Self>, Box<Self>),
    /// Left-to-right disjunction.
    Or(Box<Self>, Box<Self>),
    /// Exact Boolean equality or inequality.
    CompareTruth {
        /// First Boolean operand.
        left: Box<Self>,
        /// Second Boolean operand.
        right: Box<Self>,
        /// True for inequality.
        negate: bool,
    },
    /// Comparison of two values of the same protocol enum.
    CompareOutcome {
        /// First protocol enum operand.
        left: OutcomeValue,
        /// Second protocol enum operand.
        right: OutcomeValue,
        /// True for inequality.
        negate: bool,
    },
}

/// A typed expression yielding the observed task outcome enum.
#[derive(Debug)]
enum OutcomeValue {
    /// The task termination outcome from the rule subject.
    Field,
    /// A member of the protocol's TaskOutcome enum.
    Constant(TaskOutcome),
}
