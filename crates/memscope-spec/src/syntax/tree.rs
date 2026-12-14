//! Group expressions and declarations at their grammar boundaries for compilation.

use super::tokens::Token;

/// Index of an expression in its file's arena.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ExpressionId(pub(super) usize);

/// Parsed declarations and expression nodes, retaining source locations.
#[derive(Debug, Default, Eq, PartialEq)]
pub(crate) struct SyntaxTree<'source> {
    /// Top-level declarations in source order.
    pub(crate) declarations: Vec<Declaration<'source>>,
    /// Expressions reachable from the declarations.
    expressions: Vec<Expression<'source>>,
}

impl<'source> SyntaxTree<'source> {
    /// Record one node without nesting allocations for long operator chains.
    pub(super) fn push(&mut self, expression: Expression<'source>) -> ExpressionId {
        let id = ExpressionId(self.expressions.len());
        self.expressions.push(expression);
        id
    }

    /// Look up an expression index issued by this tree.
    pub(crate) fn expression(&self, id: ExpressionId) -> &Expression<'source> {
        &self.expressions[id.0]
    }
}

/// A syntactically valid top-level declaration.
#[derive(Debug, Eq, PartialEq)]
pub(crate) enum Declaration<'source> {
    /// A rule and its parsed body.
    Rule(Rule<'source>),
    /// A local criterion with the author's original JSON string spelling.
    Criterion {
        /// Exact extent of the declaration, including its terminator.
        span: std::ops::Range<usize>,
        /// Name introduced by this declaration.
        name: Token<'source>,
        /// Quoted criterion text.
        text: Token<'source>,
    },
}

/// A rule ready for subject, name, and expression resolution.
#[derive(Debug, Eq, PartialEq)]
pub(crate) struct Rule<'source> {
    /// Exact extent of the declaration in the approved file.
    pub(crate) span: std::ops::Range<usize>,
    /// Name of the declared rule.
    pub(crate) name: Token<'source>,
    /// Optional independent input, always of type `Collection<String>`.
    pub(crate) parameter: Option<Token<'source>>,
    /// Declared observation variant following `on`.
    pub(crate) subject: Token<'source>,
    /// Name bound to the subject observation.
    pub(crate) alias: Token<'source>,
    /// Lazy bindings in scope for the applicability expression.
    pub(crate) before_when: Vec<Binding<'source>>,
    /// Optional Boolean applicability expression.
    pub(crate) when: Option<ExpressionId>,
    /// Additional lazy bindings declared after the applicability expression.
    pub(crate) after_when: Vec<Binding<'source>>,
    /// Boolean obligations in source order.
    pub(crate) requirements: Vec<ExpressionId>,
}

/// A named expression in a let declaration or a primitive call.
#[derive(Debug, Eq, PartialEq)]
pub(crate) struct Binding<'source> {
    /// Identifier or argument label.
    pub(crate) name: Token<'source>,
    /// Expression assigned to the name.
    pub(crate) value: ExpressionId,
}

/// The two syntactically distinct argument forms.
#[derive(Debug, Eq, PartialEq)]
pub(crate) enum Arguments<'source> {
    /// A single positional argument.
    Positional(ExpressionId),
    /// One or more named arguments in source order, including any duplicates.
    Named(Vec<Binding<'source>>),
}

/// A grammar-validated expression before name and type resolution.
#[derive(Debug, Eq, PartialEq)]
pub(crate) enum Expression<'source> {
    /// A bare name or literal.
    Primary(Token<'source>),
    /// A static dotted field name.
    Field {
        /// Parent expression being accessed.
        parent: ExpressionId,
        /// Field name and its source location.
        name: Token<'source>,
    },
    /// A prefix operator and its operand.
    Unary {
        /// Operator spelling and location.
        operator: Token<'source>,
        /// Expression under the operator.
        operand: ExpressionId,
    },
    /// An infix operator and its ordered operands.
    Binary {
        /// Operator spelling and location.
        operator: Token<'source>,
        /// First operand.
        left: ExpressionId,
        /// Second operand.
        right: ExpressionId,
    },
    /// A two-part static primitive name followed by arguments.
    Call {
        /// Primitive namespace.
        namespace: Token<'source>,
        /// Primitive name within the namespace.
        name: Token<'source>,
        /// Expressions supplied by the caller.
        arguments: Arguments<'source>,
    },
    /// A quantifier or a projection over the original collection slots.
    Collection {
        /// The `all`, `exists` or `map` keyword.
        operator: Token<'source>,
        /// Local name in scope in the body.
        binding: Token<'source>,
        /// Expression producing the collection to traverse.
        collection: ExpressionId,
        /// Predicate or projection for each element.
        body: ExpressionId,
    },
}

impl<'source> Expression<'source> {
    /// Find the token associated with the expression's root.
    pub(crate) fn token(&self) -> Token<'source> {
        match *self {
            Self::Primary(token) => token,
            Self::Field { name, .. } | Self::Call { name, .. } => name,
            Self::Unary { operator, .. }
            | Self::Binary { operator, .. }
            | Self::Collection { operator, .. } => operator,
        }
    }
}
