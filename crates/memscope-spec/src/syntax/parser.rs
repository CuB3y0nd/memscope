//! Parse canonical source into a lossless, syntax-guided layout.

use super::SourceError;
use super::tokens::{Kind, Token};
use super::tree::{Arguments, Binding, Declaration, Expression, ExpressionId, Rule, SyntaxTree};

/// Bound nested expressions before entering another recursive production.
const MAX_NESTING: usize = 128;

/// One layout decision made by the grammar production.
pub(crate) enum Piece<'source> {
    /// A source token or comment at its original relative position.
    Token(Token<'source>),
    /// Separate adjacent tokens when they remain on a line.
    Space,
    /// Start a new line before the next non-trivia token.
    Line,
    /// Separate logical groups with an empty line.
    Blank,
    /// Increase structural indentation.
    Indent,
    /// Decrease structural indentation.
    Dedent,
    /// Add a legal optional final comma to a multiline list.
    Comma,
    /// Start a positional argument, pointing to its matching end in this layout.
    Positional(usize),
    /// End a positional argument and restore the enclosing indentation.
    EndPositional,
    /// Allow a long expression to continue on another line.
    Wrap,
}

/// The shared grammar result consumed by formatting and typed compilation.
pub(crate) struct ParsedFile<'source> {
    /// Source tokens and layout decisions.
    pub(crate) layout: Vec<Piece<'source>>,
    /// Structured grammar nodes.
    pub(crate) tree: SyntaxTree<'source>,
}

/// Parse one complete source file, including its trailing comments.
pub(super) fn parse<'source>(
    source: &'source str,
    tokens: &[Token<'source>],
) -> Result<ParsedFile<'source>, SourceError> {
    let mut parser = Parser {
        source,
        tokens,
        next: 0,
        layout: Vec::with_capacity(tokens.len()),
        tree: SyntaxTree::default(),
    };
    parser.file()?;
    Ok(ParsedFile {
        layout: parser.layout,
        tree: parser.tree,
    })
}

/// One parser shared by source validation and formatting.
struct Parser<'tokens, 'source> {
    /// Complete source for positional errors.
    source: &'source str,
    /// Lexical tokens including comments.
    tokens: &'tokens [Token<'source>],
    /// Next unconsumed token or trivia index.
    next: usize,
    /// Tokens and spacing selected at their grammar production.
    layout: Vec<Piece<'source>>,
    /// Structured declarations and expressions validated by the parser.
    tree: SyntaxTree<'source>,
}

impl<'source> Parser<'_, 'source> {
    /// Parse local criteria and rules in declaration order.
    fn file(&mut self) -> Result<(), SourceError> {
        while self.peek().is_some() {
            if !self.tree.declarations.is_empty() {
                self.layout.push(Piece::Blank);
            }
            if self.at_word("rule") {
                let rule = self.rule()?;
                self.tree.declarations.push(Declaration::Rule(rule));
            } else if self.at_word("criterion") {
                let start = self.read_word("criterion")?.start;
                self.layout.push(Piece::Space);
                let name = self.ident()?;
                self.layout.push(Piece::Space);
                self.read(Kind::Assign, "expected '=' after criterion name")?;
                self.layout.push(Piece::Space);
                let text = self.read(Kind::String, "expected a criterion string")?;
                let end = self
                    .read(Kind::Semicolon, "expected ';' after criterion")?
                    .span()
                    .end;
                self.tree.declarations.push(Declaration::Criterion {
                    span: start..end,
                    name,
                    text,
                });
            } else {
                return Err(self.error("expected a rule or criterion declaration"));
            }
        }
        self.comments();
        Ok(())
    }

    /// Parse a subject, optional applicability, and mandatory requirements.
    fn rule(&mut self) -> Result<Rule<'source>, SourceError> {
        let start = self.read_word("rule")?.start;
        self.layout.push(Piece::Space);
        let name = self.ident()?;
        let parameter = if self.at(Kind::LeftParen) {
            self.advance();
            let parameter = self.ident()?;
            self.read(Kind::Colon, "expected ':' after the parameter name")?;
            self.layout.push(Piece::Space);
            for part in ["Collection", "<", "String", ">"] {
                if self.peek().is_none_or(|token| token.text != part) {
                    return Err(self.error("expected parameter type Collection<String>"));
                }
                self.advance();
            }
            self.read(
                Kind::RightParen,
                "expected ')' after the single rule parameter",
            )?;
            Some(parameter)
        } else {
            None
        };
        self.layout.push(Piece::Space);
        self.read(Kind::LeftBrace, "expected '{' before the rule body")?;
        self.layout.extend([Piece::Indent, Piece::Line]);
        self.read_word("on")?;
        self.layout.push(Piece::Space);
        let subject = self.ident()?;
        self.layout.push(Piece::Space);
        self.read_word("as")?;
        self.layout.push(Piece::Space);
        let alias = self.ident()?;
        self.read(Kind::Semicolon, "expected ';' after rule subject")?;
        let before_when = self.bindings()?;
        let (when, after_when) = if self.at_word("when") {
            self.layout.push(Piece::Blank);
            let when = self.expression_statement("when")?;
            (Some(when), self.bindings()?)
        } else {
            (None, Vec::new())
        };
        self.layout.push(Piece::Blank);
        let mut requirements = vec![self.expression_statement("require")?];
        while self.at_word("require") {
            self.layout.push(Piece::Line);
            requirements.push(self.expression_statement("require")?);
        }
        self.comments();
        self.layout.extend([Piece::Dedent, Piece::Line]);
        let end = self
            .read(Kind::RightBrace, "expected '}' after rule requirements")?
            .span()
            .end;
        Ok(Rule {
            span: start..end,
            name,
            parameter,
            subject,
            alias,
            before_when,
            when,
            after_when,
            requirements,
        })
    }

    /// Keep lazy bindings in their source order on each side of `when`.
    fn bindings(&mut self) -> Result<Vec<Binding<'source>>, SourceError> {
        let mut bindings = Vec::new();
        while self.at_word("let") {
            self.layout.push(if bindings.is_empty() {
                Piece::Blank
            } else {
                Piece::Line
            });
            self.advance();
            self.layout.push(Piece::Space);
            let name = self.ident()?;
            self.layout.push(Piece::Space);
            self.read(Kind::Assign, "expected '=' after binding name")?;
            self.layout.push(Piece::Space);
            let value = self.expression(0, 0)?;
            self.read(Kind::Semicolon, "expected ';' after binding")?;
            bindings.push(Binding { name, value });
        }
        Ok(bindings)
    }

    /// Parse a guarded expression or requirement through its semicolon.
    fn expression_statement(&mut self, keyword: &'static str) -> Result<ExpressionId, SourceError> {
        self.read_word(keyword)?;
        self.layout.push(Piece::Space);
        let expression = self.expression(0, 0)?;
        self.read(Kind::Semicolon, "expected ';' after rule expression")?;
        Ok(expression)
    }

    /// Parse left-associative operators by binding power.
    ///
    /// Equality and order allow only one occurrence per precedence level.
    fn expression(&mut self, minimum: u8, depth: usize) -> Result<ExpressionId, SourceError> {
        if depth >= MAX_NESTING {
            return Err(self.diagnostic("MSPEC_LIMIT", "expression nesting limit exceeded"));
        }
        let mut prefix = Vec::new();
        while let Some(operator) = self.peek().filter(|token| token.kind == Kind::Not) {
            self.advance();
            prefix.push(operator);
        }
        let mut left = self.primary(depth)?;
        while self.at(Kind::Dot) {
            self.advance();
            let name = self.read(Kind::Word, "expected a field name after '.'")?;
            left = self.tree.push(Expression::Field { parent: left, name });
        }
        for operator in prefix.into_iter().rev() {
            left = self.tree.push(Expression::Unary {
                operator,
                operand: left,
            });
        }
        let mut comparison = None;
        while let Some((operator, (precedence, single))) = self
            .peek()
            .and_then(|token| infix(token.kind).map(|binding| (token, binding)))
        {
            if precedence < minimum {
                break;
            }
            if single && comparison == Some(precedence) {
                return Err(self.error("chained comparisons require explicit grouping"));
            }
            comparison = single.then_some(precedence);
            self.layout.push(Piece::Wrap);
            self.advance();
            self.layout.push(Piece::Space);
            let right = self.expression(precedence + 1, depth + 1)?;
            left = self.tree.push(Expression::Binary {
                operator,
                left,
                right,
            });
        }
        Ok(left)
    }

    /// Parse literals, static calls, names, collection forms, and nested expressions.
    fn primary(&mut self, depth: usize) -> Result<ExpressionId, SourceError> {
        let token = self
            .peek()
            .ok_or_else(|| self.error("expected an expression"))?;
        let expression = match token.kind {
            Kind::Integer | Kind::String => {
                self.advance();
                Expression::Primary(token)
            }
            Kind::LeftParen => {
                self.advance();
                let inner = self.expression(0, depth + 1)?;
                self.read(Kind::RightParen, "expected ')' after expression")?;
                return Ok(inner);
            }
            Kind::Word => match token.text {
                "true" | "false" => {
                    self.advance();
                    Expression::Primary(token)
                }
                "all" | "exists" | "map" => {
                    self.advance();
                    self.layout.push(Piece::Space);
                    let binding = self.ident()?;
                    self.layout.push(Piece::Space);
                    self.read_word("in")?;
                    self.layout.push(Piece::Space);
                    let collection = self.expression(0, depth + 1)?;
                    self.layout.push(Piece::Space);
                    self.read(Kind::LeftBrace, "expected '{' after the collection")?;
                    self.layout.extend([Piece::Indent, Piece::Line]);
                    let body = self.expression(0, depth + 1)?;
                    self.comments();
                    self.layout.extend([Piece::Dedent, Piece::Line]);
                    self.read(
                        Kind::RightBrace,
                        "expected '}' after the collection expression",
                    )?;
                    Expression::Collection {
                        operator: token,
                        binding,
                        collection,
                        body,
                    }
                }
                _ => {
                    let namespace = self.ident()?;
                    if self.ahead(&[Kind::Dot, Kind::Word, Kind::LeftParen]) {
                        self.advance();
                        let name = self.ident()?;
                        let arguments = self.arguments(depth)?;
                        Expression::Call {
                            namespace,
                            name,
                            arguments,
                        }
                    } else {
                        Expression::Primary(namespace)
                    }
                }
            },
            _ => return Err(self.error("expected an expression")),
        };
        Ok(self.tree.push(expression))
    }

    /// Match a short sequence of significant tokens without consuming comments.
    fn ahead(&self, kinds: &[Kind]) -> bool {
        let mut tokens = self.tokens[self.next..]
            .iter()
            .filter(|token| token.kind != Kind::Comment);
        kinds
            .iter()
            .all(|kind| tokens.next().is_some_and(|token| token.kind == *kind))
    }

    /// A colon after the first word selects named arguments, including keyword labels.
    fn arguments(&mut self, depth: usize) -> Result<Arguments<'source>, SourceError> {
        self.advance();
        let arguments = if self.ahead(&[Kind::Word, Kind::Colon]) {
            self.layout.extend([Piece::Indent, Piece::Line]);
            let mut arguments = Vec::new();
            loop {
                let name = self.read(Kind::Word, "expected a named argument")?;
                self.read(Kind::Colon, "expected ':' after argument name")?;
                self.layout.push(Piece::Space);
                let value = self.expression(0, depth + 1)?;
                arguments.push(Binding { name, value });
                if !self.at(Kind::Comma) {
                    self.layout.push(Piece::Comma);
                    break;
                }
                self.advance();
                if self.at(Kind::RightParen) {
                    break;
                }
                self.layout.push(Piece::Line);
            }
            self.comments();
            self.layout.extend([Piece::Dedent, Piece::Line]);
            Arguments::Named(arguments)
        } else {
            let start = self.layout.len();
            self.layout.push(Piece::Positional(start));
            let value = self.expression(0, depth + 1)?;
            if self.at(Kind::Comma) {
                self.advance();
            } else {
                self.layout.push(Piece::Comma);
            }
            self.comments();
            self.layout[start] = Piece::Positional(self.layout.len());
            self.layout.push(Piece::EndPositional);
            Arguments::Positional(value)
        };
        self.read(Kind::RightParen, "expected ')' after call arguments")?;
        Ok(arguments)
    }

    /// Read a declaration or call-path identifier.
    fn ident(&mut self) -> Result<Token<'source>, SourceError> {
        let token = self
            .peek()
            .filter(|token| token.kind == Kind::Word && !reserved(token.text))
            .ok_or_else(|| self.error("expected a non-reserved identifier"))?;
        self.advance();
        Ok(token)
    }

    /// Read a context-specific keyword.
    fn read_word(&mut self, word: &'static str) -> Result<Token<'source>, SourceError> {
        if let Some(token) = self
            .peek()
            .filter(|token| token.kind == Kind::Word && token.text == word)
        {
            self.advance();
            Ok(token)
        } else {
            Err(self.error(match word {
                "on" => "expected 'on' at the start of the rule",
                "as" => "expected 'as' after the rule subject",
                "in" => "expected 'in' before the collection",
                "require" => "expected a rule requirement",
                _ => "expected keyword",
            }))
        }
    }

    /// Read punctuation or a literal of the requested category.
    fn read(&mut self, kind: Kind, message: &'static str) -> Result<Token<'source>, SourceError> {
        let token = self
            .peek()
            .filter(|token| token.kind == kind)
            .ok_or_else(|| self.error(message))?;
        self.advance();
        Ok(token)
    }

    /// Test the next significant token's lexical category.
    fn at(&self, kind: Kind) -> bool {
        self.peek().is_some_and(|token| token.kind == kind)
    }

    /// Test the full spelling of a keyword without prefix matches.
    fn at_word(&self, word: &str) -> bool {
        self.peek()
            .is_some_and(|token| token.kind == Kind::Word && token.text == word)
    }

    /// Inspect the next significant token, skipping comments.
    fn peek(&self) -> Option<Token<'source>> {
        self.tokens[self.next..]
            .iter()
            .find(|token| token.kind != Kind::Comment)
            .copied()
    }

    /// Retain all comments before the next significant token.
    fn comments(&mut self) {
        while let Some(token) = self
            .tokens
            .get(self.next)
            .filter(|token| token.kind == Kind::Comment)
        {
            self.layout.push(Piece::Token(*token));
            self.next += 1;
        }
    }

    /// Retain one significant token with its preceding comment trivia.
    fn advance(&mut self) {
        self.comments();
        if let Some(token) = self.tokens.get(self.next) {
            self.layout.push(Piece::Token(*token));
            self.next += 1;
        }
    }

    /// Point a grammar error at the next significant token or end of file.
    fn error(&self, message: &'static str) -> SourceError {
        self.diagnostic("MSPEC_SYNTAX", message)
    }

    /// Use a whole token span, or a zero-width span for a missing token at EOF.
    fn diagnostic(&self, code: &'static str, message: &'static str) -> SourceError {
        let end = self.source.len();
        let span = self.peek().map_or(end..end, Token::span);
        SourceError::new(self.source, span, code, message)
    }
}

/// Return precedence and whether the production allows only one comparison.
fn infix(kind: Kind) -> Option<(u8, bool)> {
    match kind {
        Kind::Or => Some((1, false)),
        Kind::And => Some((2, false)),
        Kind::Equality => Some((3, true)),
        Kind::Order => Some((4, true)),
        _ => None,
    }
}

/// The reserved keyword set for a local name or static call segment.
fn reserved(word: &str) -> bool {
    matches!(
        word,
        "rule"
            | "criterion"
            | "on"
            | "as"
            | "let"
            | "when"
            | "require"
            | "all"
            | "exists"
            | "map"
            | "in"
            | "true"
            | "false"
    )
}
