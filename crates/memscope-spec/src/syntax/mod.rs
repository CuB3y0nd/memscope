//! Tokenize MemSpec source and validate its grammar before rendering.

mod parser;
mod tokens;
mod tree;

use std::ops::Range;

use thiserror::Error;

pub(crate) use parser::Piece;
pub(crate) use tokens::Token;
pub(crate) use tree::{
    Arguments, Binding, Declaration, Expression, ExpressionId, Rule, SyntaxTree,
};

/// Upper bound on UTF-8 bytes accepted for one specification file.
pub const MAX_SOURCE_BYTES: usize = 256 * 1024;

/// A source diagnostic shared by formatting and static compilation.
#[derive(Debug, Error)]
#[error("{line}:{column}: {code}: {message}")]
pub struct SourceError {
    /// Stable diagnostic category independent of the displayed message.
    pub code: &'static str,
    /// Zero-based half-open UTF-8 byte range in the original file, empty at EOF.
    pub span: Range<usize>,
    /// One-based source line.
    pub line: usize,
    /// One-based Unicode character column.
    pub column: usize,
    /// Human-readable explanation without source values.
    pub message: &'static str,
}

impl SourceError {
    /// Locate the first undecodable byte using only the valid source prefix.
    #[must_use]
    pub fn encoding(error: &std::string::FromUtf8Error) -> Self {
        let offset = error.utf8_error().valid_up_to();
        let prefix = std::str::from_utf8(&error.as_bytes()[..offset]).unwrap_or_default();
        Self::new(
            prefix,
            offset..offset,
            "MSPEC_ENCODING",
            "expected UTF-8 source",
        )
    }

    /// Locate an unexpected character at a UTF-8 boundary or at EOF.
    pub(crate) fn at(source: &str, offset: usize, message: &'static str) -> Self {
        let width = source[offset..].chars().next().map_or(0, char::len_utf8);
        Self::new(source, offset..offset + width, "MSPEC_LEXICAL", message)
    }

    /// Attach a diagnostic to a complete source span.
    pub(crate) fn new(
        source: &str,
        span: Range<usize>,
        code: &'static str,
        message: &'static str,
    ) -> Self {
        let (line, column) = source_location(source, span.start);
        Self {
            code,
            span,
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

/// Validate source and retain the tokens and layout chosen by the grammar.
///
/// Reports source size, lexer, and grammar failures before formatting.
pub(crate) fn parse(source: &str) -> Result<parser::ParsedFile<'_>, SourceError> {
    if source.len() > MAX_SOURCE_BYTES {
        return Err(SourceError::new(
            source,
            source.floor_char_boundary(MAX_SOURCE_BYTES)..source.len(),
            "MSPEC_LIMIT",
            "file exceeds its source byte limit",
        ));
    }
    let tokens = tokens::lex(source)?;
    parser::parse(source, &tokens)
}

#[cfg(test)]
mod tests {
    use super::{SyntaxTree, parser, tokens};
    use crate::format_source;

    /// Remove offsets before constructing the tree so every other token and node must match.
    fn normalized_tree(source: &str) -> SyntaxTree<'_> {
        let mut tokens = tokens::lex(source).expect("lex source");
        for token in &mut tokens {
            token.start = 0;
        }
        parser::parse(source, &tokens).expect("parse source").tree
    }

    #[test]
    fn formatting_preserves_the_normalized_tree() {
        let source = r#"criterion matches="support the claim";
            rule check(reference:Collection<String>){
                on TaskResult as e;
                let actual=content.text(e.payload.output,);
                when e.payload.outcome==TaskOutcome.Completed;
                let evidence=map item in reference{item};
                require semantic.satisfies(criterion:matches,actual:actual,evidence:evidence);
                require !(false||true)&&exists item in evidence{item==actual};
            }"#;
        let formatted = format_source(source).expect("format source");
        assert_eq!(normalized_tree(source), normalized_tree(&formatted));
    }
}
