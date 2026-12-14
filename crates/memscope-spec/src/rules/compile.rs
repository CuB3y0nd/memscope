//! Resolve single-file declarations and type-check every branch before evaluation.

mod expressions;

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::ops::Range;
use std::sync::Arc;

use memscope_protocol::ObservationType;
use sha2::{Digest, Sha256};

use super::types::{self, SUBJECTS, Type};
use super::{CompileEnvironment, CompiledRule, Node, Value};
use crate::syntax::{self, Binding, Declaration, ExpressionId, Rule};
use crate::syntax::{SourceError, SyntaxTree, Token};

/// Maximum expression depth including references through local bindings.
const MAX_DEPTH: usize = 128;

/// Compile the declarations of one standalone MSL file in source order.
///
/// This pure check does not resolve observations, independent inputs, approvals
/// or live capabilities. Each call has an isolated declaration namespace.
///
/// # Errors
///
/// Returns the first positioned syntax, scope, type, signature or budget error.
/// An invalid declaration prevents a partial result for the file.
pub fn compile_source(source: &str) -> Result<Vec<CompiledRule>, SourceError> {
    let parsed = syntax::parse(source)?;
    let digest = Sha256::digest(source).into();
    let mut names = HashSet::new();
    for declaration in &parsed.tree.declarations {
        let name = match declaration {
            Declaration::Rule(rule) => rule.name,
            Declaration::Criterion { name, .. } => *name,
        };
        if types::reserved(name.text) {
            return Err(error(
                source,
                name,
                "MSPEC_NAME",
                "declaration shadows a reserved name",
            ));
        }
        if !names.insert(name.text) {
            return Err(error(source, name, "MSPEC_NAME", "duplicate declaration"));
        }
    }
    let mut criteria = HashMap::new();
    let mut rules = Vec::new();
    for declaration in &parsed.tree.declarations {
        match declaration {
            Declaration::Criterion { span, name, text } => {
                let decoded: String = serde_json::from_str(text.text)
                    .map_err(|_| error(source, *text, "MSPEC_LEXICAL", "invalid criterion"))?;
                criteria.insert(
                    name.text,
                    Criterion {
                        span: span.clone(),
                        text: Arc::from(decoded),
                    },
                );
            }
            Declaration::Rule(rule) => {
                let Some(&subject) = SUBJECTS.iter().find(|&&kind| kind == rule.subject.text)
                else {
                    return Err(error(
                        source,
                        rule.subject,
                        "MSPEC_SUBJECT",
                        "unknown observation event kind",
                    ));
                };
                let compiled = CompiledRule {
                    name: rule.name.text.to_owned(),
                    span: rule.span.clone(),
                    criterion_spans: BTreeMap::new(),
                    subject,
                    parameter: rule.parameter.map(|name| name.text.to_owned()),
                    source_digest: digest,
                    environment: CompileEnvironment::CURRENT,
                    event_queries: BTreeSet::new(),
                    primitives: BTreeSet::new(),
                    fields: BTreeSet::new(),
                    nodes: Vec::new(),
                    when: None,
                    requirements: Vec::new(),
                };
                rules.push(
                    Compiler {
                        source,
                        tree: &parsed.tree,
                        names: &names,
                        criteria: &criteria,
                        locals: HashMap::new(),
                        compiled,
                    }
                    .rule(rule)?,
                );
            }
        }
    }
    Ok(rules)
}

/// A resolved criterion and its original declaration in the specification.
struct Criterion {
    span: Range<usize>,
    text: Arc<str>,
}

/// The file namespace is read-only. Each rule owns its lexical bindings and typed nodes.
struct Compiler<'file, 's> {
    /// Original source for stable byte and line positions.
    source: &'s str,
    /// Shared syntax from the formatter's parser.
    tree: &'file SyntaxTree<'s>,
    /// All declaration names, including later declarations that cannot be shadowed.
    names: &'file HashSet<&'s str>,
    /// Criteria visible at this declaration.
    criteria: &'file HashMap<&'s str, Criterion>,
    /// Current lexical bindings to typed nodes.
    locals: HashMap<&'s str, usize>,
    /// Result under construction, never returned on an error.
    compiled: CompiledRule,
}

impl<'s> Compiler<'_, 's> {
    /// Check the guard before introducing bindings declared after it.
    fn rule(mut self, rule: &Rule<'s>) -> Result<CompiledRule, SourceError> {
        if let Some(name) = rule.parameter {
            self.bind_input(
                name,
                Type::Field(ObservationType::Text).collection(),
                Value::Parameter,
            )?;
        }
        self.bind_input(
            rule.alias,
            Type::Field(ObservationType::Event(self.compiled.subject)),
            Value::Subject,
        )?;
        self.bindings(&rule.before_when)?;
        self.compiled.when = rule.when.map(|id| self.boolean(id, 0)).transpose()?;
        self.bindings(&rule.after_when)?;
        for &id in &rule.requirements {
            let checked = self.boolean(id, 0)?;
            self.compiled.requirements.push(checked);
        }
        Ok(self.compiled)
    }

    /// Introduce a subject, collection element or independent parameter.
    fn bind_input(&mut self, name: Token<'s>, ty: Type, value: Value) -> Result<(), SourceError> {
        let id = self.node(name, ty, value, 0)?;
        self.bind(name, id)
    }

    /// Resolve a let before exposing its name. An uncontextualized integer defaults to Int.
    fn bindings(&mut self, bindings: &[Binding<'s>]) -> Result<(), SourceError> {
        for binding in bindings {
            let id = self.expression(binding.value, 0)?;
            self.default_integer(id, binding.name)?;
            self.bind(binding.name, id)?;
        }
        Ok(())
    }

    /// Disallow shadowing in every active lexical scope.
    fn bind(&mut self, name: Token<'s>, id: usize) -> Result<(), SourceError> {
        if types::reserved(name.text)
            || self.names.contains(name.text)
            || self.locals.contains_key(name.text)
        {
            return Err(self.error(
                name,
                "MSPEC_NAME",
                "binding shadows a declaration or reserved name",
            ));
        }
        self.locals.insert(name.text, id);
        Ok(())
    }

    /// Check a Boolean use site without coercion.
    fn boolean(&mut self, id: ExpressionId, depth: usize) -> Result<usize, SourceError> {
        let checked = self.expression(id, depth)?;
        if self.compiled.nodes[checked].ty != Type::Field(ObservationType::Bool) {
            return Err(self.error(
                self.tree.expression(id).token(),
                "MSPEC_TYPE",
                "expected a Boolean expression",
            ));
        }
        Ok(checked)
    }

    /// Append a typed expression after bounding even long chains of let references.
    fn node(
        &mut self,
        token: Token<'_>,
        ty: Type,
        value: Value,
        depth: usize,
    ) -> Result<usize, SourceError> {
        if depth >= MAX_DEPTH {
            return Err(self.error(token, "MSPEC_LIMIT", "expression exceeds its depth limit"));
        }
        let index = self.compiled.nodes.len();
        let nodes = &self.compiled.nodes;
        let path = match &value {
            Value::Subject => Some(self.compiled.subject.to_owned()),
            Value::Field(_, path) => Some(path.clone()),
            Value::Element(source) => nodes[*source].path.clone(),
            Value::Collection {
                kind: super::Collection::Map,
                body,
                ..
            } => nodes[*body].path.clone(),
            Value::Call(_, arguments) => match &ty {
                Type::Collection(element) => match **element {
                    Type::Field(ObservationType::Event(kind)) => {
                        let run = nodes[arguments[0]].path.as_ref().ok_or_else(|| {
                            self.error(token, "MSPEC_TYPE", "expected a resolved run path")
                        })?;
                        self.compiled.event_queries.insert((run.clone(), kind));
                        Some(kind.to_owned())
                    }
                    Type::Field(ObservationType::MEMORY_OBSERVATION) => nodes[arguments[0]]
                        .path
                        .as_ref()
                        .map(|p| format!("obs.memories({p})[]")),
                    _ => None,
                },
                _ => None,
            },
            _ => None,
        };
        self.compiled.nodes.push(Node {
            ty,
            value,
            depth,
            path,
        });
        Ok(index)
    }

    /// Attach a stable code and exact source span to a diagnostic.
    fn error(&self, token: Token<'_>, code: &'static str, message: &'static str) -> SourceError {
        error(self.source, token, code, message)
    }
}

/// Report a complete token without converting byte positions to editor coordinates.
fn error(source: &str, token: Token<'_>, code: &'static str, message: &'static str) -> SourceError {
    SourceError::new(source, token.span(), code, message)
}
