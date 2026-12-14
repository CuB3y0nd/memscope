//! Static expression resolution. All operands are checked, including branches
//! that a particular task result can short-circuit at evaluation time.

use memscope_protocol::ObservationType::{Bool, Enum, Int, Text, UInt};

use super::{Compiler, MAX_DEPTH, SourceError};
use crate::rules::signatures::PRIMITIVES;
use crate::rules::types::{self, Type};
use crate::rules::{Binary, Collection, Value};
use crate::syntax::{Arguments, Expression, ExpressionId, Token};

impl<'s> Compiler<'_, 's> {
    /// Resolve one expression and return its index in the checked rule.
    pub(super) fn expression(
        &mut self,
        id: ExpressionId,
        depth: usize,
    ) -> Result<usize, SourceError> {
        let expression = self.tree.expression(id);
        let token = expression.token();
        if depth >= MAX_DEPTH {
            return Err(self.error(token, "MSPEC_LIMIT", "expression exceeds its depth limit"));
        }
        let next = depth + 1;
        match *expression {
            Expression::Primary(name) => self.primary(name),
            Expression::Field { parent, name } => self.field(parent, name, next),
            Expression::Unary { operand, .. } => {
                let child = self.boolean(operand, next)?;
                self.node(
                    token,
                    Type::Field(Bool),
                    Value::Not(child),
                    self.compiled.nodes[child].depth + 1,
                )
            }
            Expression::Binary {
                operator,
                left,
                right,
            } => {
                let left = self.expression(left, next)?;
                let right = self.expression(right, next)?;
                self.binary(operator, left, right)
            }
            Expression::Call {
                namespace,
                name,
                ref arguments,
            } => self.call(namespace, name, arguments, next),
            Expression::Collection {
                operator,
                binding,
                collection,
                body,
            } => {
                let source = self.expression(collection, next)?;
                let Type::Collection(element) = &self.compiled.nodes[source].ty else {
                    return Err(self.error(operator, "MSPEC_TYPE", "expected a collection"));
                };
                self.bind_input(binding, *element.clone(), Value::Element(source))?;
                let body = if operator.text == "map" {
                    let value = self.expression(body, next)?;
                    self.default_integer(value, operator)?;
                    value
                } else {
                    self.boolean(body, next)?
                };
                let slot = self.locals[binding.text];
                self.locals.remove(binding.text);
                let nodes = &self.compiled.nodes;
                let (ty, operation) = match operator.text {
                    "map" => (nodes[body].ty.clone().collection(), Collection::Map),
                    "all" => (Type::Field(Bool), Collection::All),
                    "exists" => (Type::Field(Bool), Collection::Exists),
                    _ => {
                        return Err(self.error(
                            operator,
                            "MSPEC_TYPE",
                            "unknown collection operator",
                        ));
                    }
                };
                let value = Value::Collection {
                    kind: operation,
                    source,
                    slot,
                    body,
                };
                self.node(
                    token,
                    ty,
                    value,
                    1 + nodes[source].depth.max(nodes[body].depth),
                )
            }
        }
    }

    /// Resolve a literal, local binding or previously declared criterion.
    fn primary(&mut self, token: Token<'s>) -> Result<usize, SourceError> {
        let (ty, value) =
            match token.text {
                "true" | "false" => (Type::Field(Bool), Value::Boolean(token.text == "true")),
                text if text.starts_with('"') => (
                    Type::Field(Text),
                    Value::Text(
                        serde_json::from_str(text)
                            .map_err(|_| self.error(token, "MSPEC_LEXICAL", "invalid string"))?,
                    ),
                ),
                text if text.starts_with(|ch: char| ch.is_ascii_digit()) => {
                    let number = text.parse().map_err(|_| {
                        self.error(token, "MSPEC_INTEGER", "integer exceeds UInt range")
                    })?;
                    (Type::Literal(number), Value::Integer(number))
                }
                name => {
                    let Some(criterion) = self.criteria.get(name) else {
                        return self.locals.get(name).copied().ok_or_else(|| {
                            self.error(token, "MSPEC_NAME", "unknown or unbound name")
                        });
                    };
                    self.compiled
                        .criterion_spans
                        .insert(criterion.span.start, criterion.span.end);
                    (
                        Type::Criterion,
                        Value::Criterion(name.to_owned(), criterion.text.clone()),
                    )
                }
            };
        self.node(token, ty, value, 0)
    }

    /// Narrow the payload to the selected event or resolve a closed enum member.
    fn field(
        &mut self,
        parent: ExpressionId,
        name: Token<'s>,
        depth: usize,
    ) -> Result<usize, SourceError> {
        if let Expression::Primary(namespace) = self.tree.expression(parent)
            && let Some((family, members)) = types::enum_members(namespace.text)
        {
            let Some(&member) = members.iter().find(|&&member| member == name.text) else {
                return Err(self.error(name, "MSPEC_ENUM", "unknown enum member"));
            };
            let value = Value::Member(member);
            return self.node(name, Type::Field(Enum(family)), value, 0);
        }
        let parent = self.expression(parent, depth)?;
        let node = &self.compiled.nodes[parent];
        let ty = node
            .ty
            .field(name.text)
            .ok_or_else(|| self.error(name, "MSPEC_FIELD", "unknown field for this type"))?;
        let Some(base) = &node.path else {
            return Err(self.error(name, "MSPEC_FIELD", "field has no resolvable origin"));
        };
        let slots = if matches!(ty, Type::Collection(_)) {
            "[]"
        } else {
            ""
        };
        let path = format!("{base}.{}{slots}", name.text);
        self.compiled.fields.insert(path.clone());
        let value = Value::Field(parent, path);
        self.node(name, ty, value, node.depth + 1)
    }

    /// Assign Int to a literal unless a direct comparison requires UInt.
    pub(super) fn default_integer(
        &mut self,
        id: usize,
        token: Token<'_>,
    ) -> Result<(), SourceError> {
        if let Type::Literal(number) = self.compiled.nodes[id].ty {
            if i64::try_from(number).is_err() {
                return Err(self.error(token, "MSPEC_INTEGER", "integer exceeds Int range"));
            }
            self.compiled.nodes[id].ty = Type::Field(Int);
        }
        Ok(())
    }

    /// Check the exact comparison type and reject coercion, content or entire object comparison.
    fn binary(
        &mut self,
        operator: Token<'_>,
        left: usize,
        right: usize,
    ) -> Result<usize, SourceError> {
        for (id, other) in [(left, right), (right, left)] {
            if matches!(self.compiled.nodes[id].ty, Type::Literal(_))
                && self.compiled.nodes[other].ty == Type::Field(UInt)
            {
                self.compiled.nodes[id].ty = Type::Field(UInt);
            } else {
                self.default_integer(id, operator)?;
            }
        }
        let a = &self.compiled.nodes[left];
        let b = &self.compiled.nodes[right];
        if a.ty != b.ty {
            return Err(self.error(operator, "MSPEC_TYPE", "operands must have the same type"));
        }
        let value = match operator.text {
            "&&" | "||" if a.ty == Type::Field(Bool) => {
                let op = if operator.text == "&&" {
                    Binary::And
                } else {
                    Binary::Or
                };
                Value::Binary(op, left, right)
            }
            "==" | "!=" if a.ty.supports_equality() => {
                let op = if operator.text == "==" {
                    Binary::Equal
                } else {
                    Binary::Different
                };
                Value::Binary(op, left, right)
            }
            "<" if a.ty.supports_ordering() => Value::Binary(Binary::Less, left, right),
            "<=" if a.ty.supports_ordering() => Value::Binary(Binary::LessEqual, left, right),
            ">" if a.ty.supports_ordering() => Value::Binary(Binary::Greater, left, right),
            ">=" if a.ty.supports_ordering() => Value::Binary(Binary::GreaterEqual, left, right),
            _ => {
                return Err(self.error(
                    operator,
                    "MSPEC_TYPE",
                    "operator is unavailable for this type",
                ));
            }
        };
        self.node(operator, Type::Field(Bool), value, 1 + a.depth.max(b.depth))
    }

    /// Bind named arguments by label in signature order. A count check plus
    /// exact label coverage rejects omissions, extras and duplicate arguments.
    fn call(
        &mut self,
        namespace: Token<'_>,
        name: Token<'_>,
        arguments: &Arguments<'s>,
        depth: usize,
    ) -> Result<usize, SourceError> {
        let qualified = format!("{}.{}", namespace.text, name.text);
        let Some(signature) = PRIMITIVES
            .iter()
            .find(|signature| signature.name == qualified)
        else {
            return Err(self.error(name, "MSPEC_CALL", "unknown primitive"));
        };
        let invalid = || error_arguments(self.source, name);
        let ids = match arguments {
            Arguments::Positional(id) if signature.labels.is_empty() => vec![*id],
            Arguments::Named(named) if named.len() == signature.labels.len() => signature
                .labels
                .iter()
                .map(|&label| {
                    named
                        .iter()
                        .find(|arg| arg.name.text == label)
                        .map(|arg| arg.value)
                        .ok_or_else(invalid)
                })
                .collect::<Result<Vec<_>, _>>()?,
            _ => return Err(invalid()),
        };
        let checked = ids
            .into_iter()
            .map(|id| self.expression(id, depth))
            .collect::<Result<Vec<_>, _>>()?;
        let args = checked
            .iter()
            .map(|&index| &self.compiled.nodes[index])
            .collect::<Vec<_>>();
        let ty = (signature.result)(&args)
            .ok_or_else(|| self.error(name, "MSPEC_TYPE", "primitive argument type mismatch"))?;
        let depth = args.iter().map(|node| node.depth).max().unwrap_or(0);
        self.compiled.primitives.insert(signature.name);
        let value = Value::Call(signature.name, checked);
        self.node(name, ty, value, depth + 1)
    }
}

/// Keep the same error code for missing, repeated and misplaced arguments.
fn error_arguments(source: &str, token: Token<'_>) -> SourceError {
    super::error(
        source,
        token,
        "MSPEC_ARGUMENTS",
        "use one positional argument or supply each required argument by name exactly once",
    )
}
