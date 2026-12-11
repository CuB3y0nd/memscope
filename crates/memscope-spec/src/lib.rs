//! Canonical MemSpec source syntax and formatting.

mod format;
mod syntax;
mod tokens;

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
    fn at(source: &str, offset: usize, message: &'static str) -> Self {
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

/// Format a MemSpec module while preserving its tokens, comments, and declaration order.
///
/// Formatting normalizes whitespace and adds optional trailing commas to
/// multiline named argument and record lists. Resolution and type assertions
/// belong to the separate compiler.
///
/// # Errors
///
/// Returns the source location of malformed syntax or an exceeded language
/// input limit.
pub fn format_source(source: &str) -> Result<String, SyntaxError> {
    if source.len() > MAX_SOURCE_BYTES {
        return Err(SyntaxError::at(
            source,
            0,
            "module exceeds its source byte limit",
        ));
    }
    let tokens = tokens::lex(source)?;
    let layout = syntax::parse(source, &tokens)?;
    Ok(format::render(source, layout))
}
