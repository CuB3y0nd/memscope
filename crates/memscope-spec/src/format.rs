//! Render syntax-guided spacing without interpreting the literal contents.

use crate::tokens::{Kind, Token};

/// Canonical indentation per nested body or argument list.
const INDENT_WIDTH: usize = 4;
/// Preferred column at which to break the next binary operation.
const WRAP_COLUMN: usize = 80;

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

/// Produce canonical line breaks, indentation, and spacing.
pub(crate) fn render(source: &str, layout: Vec<Piece<'_>>) -> String {
    let mut output = Output {
        text: String::with_capacity(source.len()),
        depth: 0,
        newlines: 0,
        space: false,
        continuation: false,
        column: 0,
    };
    let mut previous_end = None;
    for piece in layout {
        match piece {
            Piece::Space => output.space = true,
            Piece::Line => output.line(1),
            Piece::Blank => output.line(2),
            Piece::Indent => output.depth += 1,
            Piece::Dedent => output.depth -= 1,
            Piece::Token(token) => {
                if token.kind == Kind::Comment {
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
                    output.write(token.text.trim_end_matches('\r'));
                    output.line(after_comment);
                } else {
                    output.write(token.text);
                }
                previous_end = Some(token.start + token.text.len());
            }
            Piece::Comma => output.write(","),
            Piece::Wrap => {
                if output.column >= WRAP_COLUMN {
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
    output.text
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
