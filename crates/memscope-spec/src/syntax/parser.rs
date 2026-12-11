//! Parse canonical source into a lossless, syntax-guided layout.

use super::SyntaxError;
use super::tokens::{Kind, Token};
use super::tree::{Declaration, Expression, ExpressionId, Rule, SyntaxTree};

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
    /// Allow a long expression to continue on another line.
    Wrap,
}

/// The shared grammar result consumed by formatting and typed compilation.
pub(crate) struct ParsedModule<'source> {
    /// Source tokens and layout decisions.
    pub(crate) layout: Vec<Piece<'source>>,
    /// Structured grammar nodes.
    pub(crate) tree: SyntaxTree<'source>,
}

/// Parse one complete source file, including its trailing comments.
pub(super) fn parse<'source>(
    source: &'source str,
    tokens: &[Token<'source>],
) -> Result<ParsedModule<'source>, SyntaxError> {
    let mut parser = Parser {
        source,
        tokens,
        next: 0,
        layout: Vec::with_capacity(tokens.len()),
        tree: SyntaxTree::default(),
    };
    parser.module()?;
    Ok(ParsedModule {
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
    /// Parse imports followed by criterion and rule declarations.
    fn module(&mut self) -> Result<(), SyntaxError> {
        let mut imports = false;
        while self.at_word("import") {
            self.read_word("import")?;
            self.layout.push(Piece::Space);
            let name = self.ident()?;
            self.tree.declarations.push(Declaration::ModuleItem(name));
            self.read(Kind::Semicolon, "expected ';' after import")?;
            self.layout.push(Piece::Line);
            imports = true;
        }
        let mut separated = imports;
        while self.peek().is_some() {
            if separated {
                self.layout.push(Piece::Blank);
            }
            if self.at_word("rule") {
                let rule = self.rule()?;
                self.tree.declarations.push(Declaration::Rule(rule));
            } else if self.at_word("criterion") {
                self.read_word("criterion")?;
                self.layout.push(Piece::Space);
                let name = self.ident()?;
                self.tree.declarations.push(Declaration::ModuleItem(name));
                self.layout.push(Piece::Space);
                self.read(Kind::Assign, "expected '=' after criterion name")?;
                self.layout.push(Piece::Space);
                self.read(Kind::String, "expected a criterion string")?;
                self.read(Kind::Semicolon, "expected ';' after criterion")?;
            } else {
                return Err(self.error("expected a rule or criterion declaration"));
            }
            separated = true;
        }
        self.comments();
        Ok(())
    }

    /// Parse a subject, optional applicability, and mandatory requirements.
    fn rule(&mut self) -> Result<Rule<'source>, SyntaxError> {
        self.read_word("rule")?;
        self.layout.push(Piece::Space);
        let name = self.ident()?;
        self.layout.push(Piece::Space);
        self.read(Kind::LeftBrace, "expected '{' after rule name")?;
        self.layout.extend([Piece::Indent, Piece::Line]);
        self.read_word("on")?;
        self.layout.push(Piece::Space);
        let subject = self.ident()?;
        self.layout.push(Piece::Space);
        self.read_word("as")?;
        self.layout.push(Piece::Space);
        let alias = self.ident()?;
        self.read(Kind::Semicolon, "expected ';' after rule subject")?;
        let mut binding = self.bindings()?;
        let when = if self.at_word("when") {
            self.layout.push(Piece::Blank);
            let when = self.expression_statement("when")?;
            binding = binding.or(self.bindings()?);
            Some(when)
        } else {
            None
        };
        self.layout.push(Piece::Blank);
        let mut requirements = vec![self.expression_statement("require")?];
        while self.at_word("require") {
            self.layout.push(Piece::Line);
            requirements.push(self.expression_statement("require")?);
        }
        self.comments();
        self.layout.extend([Piece::Dedent, Piece::Line]);
        self.read(Kind::RightBrace, "expected '}' after rule requirements")?;
        Ok(Rule {
            name,
            subject,
            alias,
            binding,
            when,
            requirements,
        })
    }

    /// Read a consecutive group of lazy bindings and retain the first declaration.
    fn bindings(&mut self) -> Result<Option<Token<'source>>, SyntaxError> {
        let first = self.peek().filter(|token| token.text == "let");
        if first.is_some() {
            self.layout.push(Piece::Blank);
            while self.at_word("let") {
                self.read_word("let")?;
                self.layout.push(Piece::Space);
                self.ident()?;
                self.layout.push(Piece::Space);
                self.read(Kind::Assign, "expected '=' after binding name")?;
                self.layout.push(Piece::Space);
                self.expression(0, 0)?;
                self.read(Kind::Semicolon, "expected ';' after binding")?;
                self.layout.push(Piece::Line);
            }
        }
        Ok(first)
    }

    /// Parse a guarded expression or requirement through its semicolon.
    fn expression_statement(&mut self, keyword: &'static str) -> Result<ExpressionId, SyntaxError> {
        self.read_word(keyword)?;
        self.layout.push(Piece::Space);
        let expression = self.expression(0, 0)?;
        self.read(Kind::Semicolon, "expected ';' after rule expression")?;
        Ok(expression)
    }

    /// Parse left-associative operators by binding power.
    ///
    /// Equality and order allow only one occurrence per precedence level.
    fn expression(&mut self, minimum: u8, depth: usize) -> Result<ExpressionId, SyntaxError> {
        if depth >= MAX_NESTING {
            return Err(self.error("expression nesting limit exceeded"));
        }
        let mut prefix = Vec::new();
        while let Some(operator) = self
            .peek()
            .filter(|token| matches!(token.kind, Kind::Not | Kind::Minus))
        {
            self.advance();
            prefix.push(operator);
        }
        let mut left = self.primary(depth)?;
        loop {
            if self.at(Kind::Dot) {
                self.advance();
                let name = self.read(Kind::Word, "expected a field name after '.'")?;
                left = self.tree.push(Expression::Field { parent: left, name });
            } else if let Some(bracket) =
                self.peek().filter(|token| token.kind == Kind::LeftBracket)
            {
                self.advance();
                self.read(Kind::String, "expected a quoted field name")?;
                self.read(Kind::RightBracket, "expected ']' after the quoted field")?;
                left = self.tree.push(Expression::Unsupported(bracket));
            } else {
                break;
            }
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

    /// Parse literals, static calls, names, records, and nested expressions.
    fn primary(&mut self, depth: usize) -> Result<ExpressionId, SyntaxError> {
        let token = self
            .peek()
            .ok_or_else(|| self.error("expected an expression"))?;
        let expression = match token.kind {
            Kind::Number | Kind::String => {
                self.advance();
                Expression::Primary(token)
            }
            Kind::LeftParen => {
                self.advance();
                let inner = self.expression(0, depth + 1)?;
                self.read(Kind::RightParen, "expected ')' after expression")?;
                return Ok(inner);
            }
            Kind::LeftBrace => {
                self.named_list(Kind::RightBrace, depth)?;
                Expression::Unsupported(token)
            }
            Kind::Word => match token.text {
                "true" | "false" | "null" => {
                    self.advance();
                    Expression::Primary(token)
                }
                "all" | "exists" | "map" => {
                    self.advance();
                    self.layout.push(Piece::Space);
                    self.ident()?;
                    self.layout.push(Piece::Space);
                    self.read_word("in")?;
                    self.layout.push(Piece::Space);
                    self.expression(0, depth + 1)?;
                    self.layout.push(Piece::Space);
                    self.read(Kind::LeftBrace, "expected '{' after the collection")?;
                    self.layout.extend([Piece::Indent, Piece::Line]);
                    self.expression(0, depth + 1)?;
                    self.comments();
                    self.layout.extend([Piece::Dedent, Piece::Line]);
                    self.read(
                        Kind::RightBrace,
                        "expected '}' after the collection expression",
                    )?;
                    Expression::Unsupported(token)
                }
                _ => {
                    let name = self.ident()?;
                    if self.is_call() {
                        while self.at(Kind::Dot) {
                            self.advance();
                            self.ident()?;
                        }
                        self.named_list(Kind::RightParen, depth)?;
                        Expression::Unsupported(name)
                    } else {
                        Expression::Primary(name)
                    }
                }
            },
            _ => return Err(self.error("expected an expression")),
        };
        Ok(self.tree.push(expression))
    }

    /// Detect a dotted static name followed by an opening parenthesis.
    fn is_call(&self) -> bool {
        let mut tokens = self.tokens[self.next..]
            .iter()
            .filter(|token| token.kind != Kind::Comment);
        loop {
            match tokens.next().map(|token| token.kind) {
                Some(Kind::LeftParen) => return true,
                Some(Kind::Dot) if tokens.next().is_some_and(|token| token.kind == Kind::Word) => {}
                _ => return false,
            }
        }
    }

    /// Parse either call arguments or record fields.
    fn named_list(&mut self, close: Kind, depth: usize) -> Result<(), SyntaxError> {
        self.advance();
        if !self.at(close) {
            self.layout.extend([Piece::Indent, Piece::Line]);
            loop {
                self.read(Kind::Word, "expected a named argument or field")?;
                self.read(Kind::Colon, "expected ':' after argument or field name")?;
                self.layout.push(Piece::Space);
                self.expression(0, depth + 1)?;
                if self.at(Kind::Comma) {
                    self.advance();
                } else if self.at(close) {
                    self.layout.push(Piece::Comma);
                } else {
                    return Err(self.error("expected ',' or the end of the list"));
                }
                if self.at(close) {
                    self.comments();
                    self.layout.extend([Piece::Dedent, Piece::Line]);
                    break;
                }
                self.layout.push(Piece::Line);
            }
        }
        self.read(close, "expected the end of the list")?;
        Ok(())
    }

    /// Read a declaration or call-path identifier.
    fn ident(&mut self) -> Result<Token<'source>, SyntaxError> {
        let token = self
            .peek()
            .filter(|token| token.kind == Kind::Word && !reserved(token.text))
            .ok_or_else(|| self.error("expected a non-reserved identifier"))?;
        self.advance();
        Ok(token)
    }

    /// Read a context-specific keyword.
    fn read_word(&mut self, word: &'static str) -> Result<(), SyntaxError> {
        if self.at_word(word) {
            self.advance();
            Ok(())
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
    fn read(&mut self, kind: Kind, message: &'static str) -> Result<Token<'source>, SyntaxError> {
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

    /// Point at the next significant token or end of module.
    fn error(&self, message: &'static str) -> SyntaxError {
        SyntaxError::at(
            self.source,
            self.peek().map_or(self.source.len(), |token| token.start),
            message,
        )
    }
}

/// Return precedence and whether the production allows only one comparison.
fn infix(kind: Kind) -> Option<(u8, bool)> {
    match kind {
        Kind::Or => Some((1, false)),
        Kind::And => Some((2, false)),
        Kind::Equality => Some((3, true)),
        Kind::Order => Some((4, true)),
        Kind::Add | Kind::Minus => Some((5, false)),
        _ => None,
    }
}

/// The reserved keyword set for a local name or static call segment.
pub(super) fn reserved(word: &str) -> bool {
    matches!(
        word,
        "import"
            | "rule"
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
            | "null"
    )
}
