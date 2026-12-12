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

/// Check a static module or rule name with the source language's spelling rules.
pub(crate) fn declaration_name(name: &str) -> bool {
    identifier(name) && !reserved_namespace(name)
}

/// Check an identifier in a declaration position that reserves language keywords.
pub(crate) fn identifier(name: &str) -> bool {
    word_name(name) && !parser::reserved(name)
}

/// Check a word token, including record fields that can use language keywords.
pub(crate) fn word_name(name: &str) -> bool {
    let bytes = name.as_bytes();
    let Some((first, rest)) = bytes.split_first() else {
        return false;
    };
    (first.is_ascii_alphabetic() || *first == b'_')
        && rest
            .iter()
            .all(|byte| byte.is_ascii_alphanumeric() || *byte == b'_')
}

/// Check built-in namespaces and currently registered enum names.
pub(crate) fn reserved_namespace(name: &str) -> bool {
    matches!(
        name,
        "schemas" | "facts" | "content" | "obs" | "semantic" | "memory" | "TaskOutcome"
    )
}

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
        let (line, column) = source_location(source, offset);
        Self {
            line,
            column,
            message,
        }
    }
}

/// Translate a UTF-8 byte offset into a one-based line and character column.
pub(crate) fn source_location(source: &str, offset: usize) -> (usize, usize) {
    let prefix = &source[..offset];
    let line = prefix.bytes().filter(|byte| *byte == b'\n').count() + 1;
    let column = prefix
        .rsplit('\n')
        .next()
        .map_or(0, |line| line.chars().count())
        + 1;
    (line, column)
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
