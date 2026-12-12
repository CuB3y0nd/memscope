//! Render syntax-guided spacing without interpreting the literal contents.

use crate::syntax::{self, MAX_SOURCE_BYTES, Piece, SourceError};

/// Canonical indentation per nested body or argument list.
const INDENT_WIDTH: usize = 4;
/// Preferred width of a line containing a call or binary operation.
const WRAP_COLUMN: usize = 80;

/// Format a MemSpec file while preserving its comments, literals, and declaration order.
///
/// Formatting normalizes whitespace and adds trailing commas to multiline
/// calls. Name resolution and signature checks belong to the compiler.
///
/// # Errors
///
/// Returns a positioned error on malformed syntax, excessive nesting, or
/// input or output exceeding [`MAX_SOURCE_BYTES`].
pub fn format_source(source: &str) -> Result<String, SourceError> {
    render(source, &syntax::parse(source)?.layout)
}

/// Produce canonical line breaks, indentation, and spacing.
fn render(source: &str, layout: &[Piece<'_>]) -> Result<String, SourceError> {
    let mut output = Output {
        text: String::with_capacity(source.len()),
        depth: 0,
        newlines: 0,
        space: false,
        continuation: false,
        column: 0,
    };
    let mut previous_end = None;
    let mut positional = Vec::new();
    for (index, piece) in layout.iter().enumerate() {
        match piece {
            Piece::Space => output.space = true,
            Piece::Line => output.line(1),
            Piece::Blank => output.line(2),
            Piece::Indent => output.depth += 1,
            Piece::Dedent => output.depth -= 1,
            Piece::Token(token) => {
                if token.is_comment() {
                    let was_inline = previous_end
                        .is_some_and(|end| !source.as_bytes()[end..token.start].contains(&b'\n'));
                    let after_comment = if was_inline {
                        output.newlines.max(1)
                    } else {
                        1
                    };
                    if was_inline && output.column > 0 {
                        output.newlines = 0;
                        output.space = true;
                    } else {
                        output.line(1);
                    }
                    output.write(token.text);
                    output.line(after_comment);
                } else {
                    output.write(token.text);
                }
                // Reserve the final newline so the result can always be parsed again.
                if output.text.len() >= MAX_SOURCE_BYTES {
                    return Err(SourceError::new(
                        source,
                        token.span(),
                        "MSPEC_LIMIT",
                        "formatted file exceeds its source byte limit",
                    ));
                }
                previous_end = Some(token.start + token.text.len());
            }
            Piece::Positional(end) => {
                let argument = &layout[index + 1..*end];
                let multiline = argument.iter().any(|piece| match piece {
                    Piece::Token(token) => token.is_comment(),
                    Piece::Line | Piece::Blank => true,
                    _ => false,
                }) || output.column + width(argument) + 1 > WRAP_COLUMN;
                positional.push(multiline);
                if multiline {
                    output.depth += 1;
                    output.line(1);
                }
            }
            Piece::EndPositional => {
                if positional.pop() == Some(true) {
                    output.depth -= 1;
                    output.line(1);
                }
            }
            Piece::Comma => {
                if positional.last() != Some(&false) {
                    output.write(",");
                }
            }
            Piece::Wrap => {
                let rest = &layout[index + 1..];
                let length = rest
                    .iter()
                    .position(|piece| matches!(piece, Piece::Wrap | Piece::Line | Piece::Blank))
                    .unwrap_or(rest.len());
                if output.column + 1 + width(&rest[..length]) > WRAP_COLUMN {
                    output.line(1);
                    output.continuation = true;
                } else {
                    output.space = true;
                }
            }
        }
    }
    if !output.text.is_empty() {
        output.text.push('\n');
    }
    Ok(output.text)
}

/// Measure one uninterrupted run of tokens in Unicode characters.
fn width(pieces: &[Piece<'_>]) -> usize {
    pieces
        .iter()
        .map(|piece| match piece {
            Piece::Space | Piece::Wrap | Piece::Comma => 1,
            Piece::Token(token) => token.text.chars().count(),
            _ => 0,
        })
        .sum()
}

/// Pending whitespace and column of the rendered source.
struct Output {
    /// Formatted source.
    text: String,
    /// Current structural indentation level.
    depth: usize,
    /// Line separators deferred until the next token.
    newlines: usize,
    /// Whether to write a space when staying on the same line.
    space: bool,
    /// Extra indentation applied to a wrapped line.
    continuation: bool,
    /// Current line width in Unicode characters.
    column: usize,
}

impl Output {
    /// Request a line break without generating trailing whitespace.
    fn line(&mut self, count: usize) {
        self.newlines = self.newlines.max(count);
        self.space = false;
        self.continuation = false;
    }

    /// Materialize pending whitespace, then write a token verbatim.
    fn write(&mut self, token: &str) {
        if self.newlines > 0 || self.text.is_empty() {
            if !self.text.is_empty() {
                self.text.extend(std::iter::repeat_n('\n', self.newlines));
            }
            self.column = (self.depth + usize::from(self.continuation)) * INDENT_WIDTH;
            self.text.extend(std::iter::repeat_n(' ', self.column));
        } else if self.space {
            self.text.push(' ');
            self.column += 1;
        }
        self.newlines = 0;
        self.space = false;
        self.continuation = false;
        self.text.push_str(token);
        self.column += token.chars().count();
    }
}
