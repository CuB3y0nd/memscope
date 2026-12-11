//! Group expressions and declarations at their grammar boundaries for compilation.

use super::tokens::Token;

/// Index of an expression in its module's arena.
#[derive(Clone, Copy)]
pub(crate) struct ExpressionId(pub(super) usize);

/// Parsed declarations and expression nodes, retaining source locations.
#[derive(Default)]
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
pub(crate) enum Declaration<'source> {
    /// A rule and its parsed body.
    Rule(Rule<'source>),
    /// An import or criterion awaiting module resolution.
    ModuleItem(Token<'source>),
}

/// A rule ready for subject, name, and expression resolution.
pub(crate) struct Rule<'source> {
    /// Name of the declared rule.
    pub(crate) name: Token<'source>,
    /// Declared observation variant following `on`.
    pub(crate) subject: Token<'source>,
    /// Name bound to the subject observation.
    pub(crate) alias: Token<'source>,
    /// First lazy binding, if present. The initial compiler requires a binding-free body.
    pub(crate) binding: Option<Token<'source>>,
    /// Optional Boolean applicability expression.
    pub(crate) when: Option<ExpressionId>,
    /// Boolean obligations in source order.
    pub(crate) requirements: Vec<ExpressionId>,
}

/// A grammar-validated expression before name and type resolution.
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
    /// A production understood by the formatter and unavailable for typed execution.
    Unsupported(Token<'source>),
}

impl<'source> Expression<'source> {
    /// Find the token associated with the expression's root.
    pub(crate) fn token(&self) -> Token<'source> {
        match *self {
            Self::Primary(token) | Self::Unsupported(token) | Self::Field { name: token, .. } => {
                token
            }
            Self::Unary { operator, .. } | Self::Binary { operator, .. } => operator,
        }
    }
}
