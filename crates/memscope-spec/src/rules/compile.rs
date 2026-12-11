//! Resolve grammar nodes to typed, side-effect-free task result rules.

use std::collections::HashSet;

use memscope_protocol::TaskOutcome;
use thiserror::Error;

use super::{Boolean, CompiledRule, OutcomeValue};
use crate::syntax::{
    self, Declaration, Expression, ExpressionId, Rule, SyntaxError, SyntaxTree, Token,
};

/// Bound structural recursion from flat infix and unary chains as well as nested syntax.
const MAX_EXPRESSION_DEPTH: usize = 128;

/// A source diagnostic emitted before a rule can be evaluated.
#[derive(Debug, Error)]
pub enum CompileError {
    /// The module could not be parsed as canonical source.
    #[error(transparent)]
    Syntax(#[from] SyntaxError),
    /// A name, type, or expression is invalid or unsupported in the compiler.
    #[error("{line}:{column}: {message}")]
    Semantic {
        /// One-based source line.
        line: usize,
        /// One-based Unicode character column.
        column: usize,
        /// Reason compilation stopped at this source position.
        message: &'static str,
    },
}

/// Compile a MemSpec source module into typed rules in declaration order.
///
/// Supports `TaskResult` subjects, exact outcome and Boolean comparisons,
/// Boolean operators, one optional `when`, and one or more `require` clauses.
/// Compiling source gives callers a pure evaluator. Approval and binding to
/// actual Journal evidence still belong to Core.
///
/// # Errors
///
/// Returns a positioned diagnostic for invalid syntax, unsupported constructs,
/// unknown names, duplicate rule names, or incompatible operand types.
pub fn compile_source(source: &str) -> Result<Vec<CompiledRule>, CompileError> {
    compile_module(source, None)
}

/// Compile a module, preserving its declared namespace when one is supplied.
pub(crate) fn compile_module(
    source: &str,
    module: Option<&str>,
) -> Result<Vec<CompiledRule>, CompileError> {
    let parsed = syntax::parse(source)?;
    let mut names = HashSet::new();
    let rules = parsed
        .tree
        .declarations
        .iter()
        .map(|declaration| match declaration {
            Declaration::Rule(rule) => {
                if let Some(shadow) = [rule.name, rule.alias]
                    .into_iter()
                    .find(|name| Some(name.text) == module)
                {
                    return Err(diagnostic(source, shadow, "name shadows the module name"));
                }
                if syntax::reserved_namespace(rule.name.text) {
                    return Err(diagnostic(
                        source,
                        rule.name,
                        "rule name shadows a reserved name",
                    ));
                }
                if !names.insert(rule.name.text) {
                    return Err(diagnostic(source, rule.name, "duplicate rule name"));
                }
                Ok(rule)
            }
            Declaration::ModuleItem(name) => Err(diagnostic(
                source,
                *name,
                "imports and criteria require a registered module",
            )),
        })
        .collect::<Result<Vec<_>, _>>()?;
    rules
        .into_iter()
        .map(|rule| {
            Compiler {
                source,
                tree: &parsed.tree,
                alias: rule.alias.text,
            }
            .rule(rule, &names)
        })
        .collect()
}

/// Resolved scalar before checking the type required at the use site.
enum Value {
    /// Boolean expression.
    Boolean(Boolean),
    /// A value from the closed task outcome enum.
    Outcome(OutcomeValue),
}

/// Source and name context used to resolve one rule.
struct Compiler<'module, 'source> {
    /// Source text for positioned diagnostics.
    source: &'source str,
    /// Grammar tree shared with the formatter.
    tree: &'module SyntaxTree<'source>,
    /// Local name bound to the selected observation.
    alias: &'source str,
}

impl Compiler<'_, '_> {
    /// Check the declaration and produce executable Boolean clauses.
    fn rule(&self, rule: &Rule<'_>, names: &HashSet<&str>) -> Result<CompiledRule, CompileError> {
        if rule.subject.text != "TaskResult" {
            return Err(self.error(rule.subject, "only the TaskResult subject is executable"));
        }
        if names.contains(self.alias) || syntax::reserved_namespace(self.alias) {
            return Err(self.error(
                rule.alias,
                "subject alias shadows a declaration or reserved name",
            ));
        }
        if let Some(binding) = rule.binding {
            return Err(self.error(binding, "local bindings are not executable yet"));
        }

        let when = rule.when.map(|id| self.boolean(id, 0)).transpose()?;
        let requirements = rule
            .requirements
            .iter()
            .map(|&id| self.boolean(id, 0))
            .collect::<Result<_, _>>()?;
        Ok(CompiledRule {
            name: rule.name.text.to_owned(),
            when,
            requirements,
        })
    }

    /// Resolve a condition or operand that must evaluate as Boolean.
    fn boolean(&self, id: ExpressionId, depth: usize) -> Result<Boolean, CompileError> {
        match self.value(id, depth)? {
            Value::Boolean(value) => Ok(value),
            Value::Outcome(_) => Err(self.error(
                self.tree.expression(id).token(),
                "expected a Boolean expression",
            )),
        }
    }

    /// Resolve one grammar node and enforce a safe bound on recursive lowering.
    fn value(&self, id: ExpressionId, depth: usize) -> Result<Value, CompileError> {
        let expression = self.tree.expression(id);
        if depth >= MAX_EXPRESSION_DEPTH {
            return Err(self.error(
                expression.token(),
                "compiled expression exceeds its depth limit",
            ));
        }
        let boolean = match *expression {
            Expression::Primary(token) => match token.text {
                "true" => Boolean::Literal(true),
                "false" => Boolean::Literal(false),
                _ => {
                    return Err(
                        self.error(token, "expected a supported literal, field or enum member")
                    );
                }
            },
            Expression::Field { parent, name } => {
                return self.outcome_value(parent, name).map(Value::Outcome);
            }
            Expression::Unary { operator, operand } if operator.text == "!" => {
                Boolean::Not(Box::new(self.boolean(operand, depth + 1)?))
            }
            Expression::Binary {
                operator,
                left,
                right,
            } => self.binary(operator, left, right, depth + 1)?,
            _ => return Err(self.error(expression.token(), "expression is not executable yet")),
        };
        Ok(Value::Boolean(boolean))
    }

    /// Resolve a canonical enum constant or the actual variant field on the subject.
    fn outcome_value(
        &self,
        parent: ExpressionId,
        name: Token<'_>,
    ) -> Result<OutcomeValue, CompileError> {
        match self.tree.expression(parent) {
            Expression::Primary(namespace) if namespace.text == "TaskOutcome" => {
                let outcome = match name.text {
                    "Completed" => TaskOutcome::Completed,
                    "Failed" => TaskOutcome::Failed,
                    "Cancelled" => TaskOutcome::Cancelled,
                    _ => return Err(self.error(name, "unknown TaskOutcome member")),
                };
                Ok(OutcomeValue::Constant(outcome))
            }
            Expression::Field {
                parent,
                name: payload,
            } if payload.text == "payload"
                && matches!(self.tree.expression(*parent), Expression::Primary(alias) if alias.text == self.alias) =>
            {
                if name.text == "outcome" {
                    Ok(OutcomeValue::Field)
                } else {
                    Err(self.error(name, "field is unavailable on the TaskResult subject"))
                }
            }
            _ => Err(self.error(
                name,
                "expected a field of the declared subject or the TaskOutcome enum",
            )),
        }
    }

    /// Enforce the operator's expected types before building a Boolean node.
    fn binary(
        &self,
        operator: Token<'_>,
        left: ExpressionId,
        right: ExpressionId,
        depth: usize,
    ) -> Result<Boolean, CompileError> {
        match operator.text {
            "&&" | "||" => {
                let left = Box::new(self.boolean(left, depth)?);
                let right = Box::new(self.boolean(right, depth)?);
                Ok(if operator.text == "&&" {
                    Boolean::And(left, right)
                } else {
                    Boolean::Or(left, right)
                })
            }
            "==" | "!=" => {
                let negate = operator.text == "!=";
                match (self.value(left, depth)?, self.value(right, depth)?) {
                    (Value::Boolean(left), Value::Boolean(right)) => Ok(Boolean::CompareTruth {
                        left: Box::new(left),
                        right: Box::new(right),
                        negate,
                    }),
                    (Value::Outcome(left), Value::Outcome(right)) => Ok(Boolean::CompareOutcome {
                        left,
                        right,
                        negate,
                    }),
                    _ => Err(self.error(operator, "comparison operands must have the same type")),
                }
            }
            _ => Err(self.error(operator, "operator is not executable yet")),
        }
    }

    /// Attach a compile diagnostic to the source token that caused it.
    fn error(&self, token: Token<'_>, message: &'static str) -> CompileError {
        diagnostic(self.source, token, message)
    }
}

/// Convert a token offset to a source location using the parser's diagnostic rules.
fn diagnostic(source: &str, token: Token<'_>, message: &'static str) -> CompileError {
    let SyntaxError { line, column, .. } = SyntaxError::at(source, token.start, message);
    CompileError::Semantic {
        line,
        column,
        message,
    }
}
