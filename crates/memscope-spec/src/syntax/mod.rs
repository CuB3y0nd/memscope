//! Tokenize MemSpec source and validate its grammar before rendering.

mod parser;
mod tokens;
mod tree;

pub(crate) use parser::{ParsedModule, Piece};
pub(crate) use tokens::Token;
pub(crate) use tree::{Declaration, Expression, ExpressionId, Rule, SyntaxTree};

use std::error::Error;
use std::fmt;

/// Upper bound on UTF-8 bytes accepted for one specification module.
pub const MAX_SOURCE_BYTES: usize = 256 * 1024;

/// An invalid source token, grammar production, or syntax resource limit.
#[derive(Debug)]
pub struct SyntaxError {
    /// One-based source line.
    pub line: usize,
    /// One-based Unicode character column.
    pub column: usize,
    /// Diagnostic for the failing production.
    message: &'static str,
}

impl SyntaxError {
    /// Locate an error at a UTF-8 token boundary or at EOF.
    pub(crate) fn at(source: &str, offset: usize, message: &'static str) -> Self {
        let prefix = &source[..offset];
        Self {
            line: prefix.bytes().filter(|byte| *byte == b'\n').count() + 1,
            column: prefix
                .rsplit('\n')
                .next()
                .map_or(0, |line| line.chars().count())
                + 1,
            message,
        }
    }
}

impl fmt::Display for SyntaxError {
    fn fmt(&self, output: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(output, "{}:{}: {}", self.line, self.column, self.message)
    }
}

impl Error for SyntaxError {}

/// Validate source and retain the tokens and layout chosen by the grammar.
///
/// Reports source size, lexer, and grammar failures before formatting.
pub(crate) fn parse(source: &str) -> Result<ParsedModule<'_>, SyntaxError> {
    if source.len() > MAX_SOURCE_BYTES {
        return Err(SyntaxError::at(
            source,
            0,
            "module exceeds its source byte limit",
        ));
    }
    let tokens = tokens::lex(source)?;
    parser::parse(source, &tokens)
}
