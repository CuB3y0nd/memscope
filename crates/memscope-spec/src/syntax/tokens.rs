//! Lexer for the sole MemSpec source dialect.

use std::ops::Range;

use super::SourceError;

/// Lexical category before checking contextual keywords.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum Kind {
    /// An ASCII identifier spelling or a keyword.
    Word,
    /// A nonnegative base-ten integer.
    Integer,
    /// A JSON string literal.
    String,
    /// A line comment.
    Comment,
    /// An opening brace.
    LeftBrace,
    /// A closing brace.
    RightBrace,
    /// An opening parenthesis.
    LeftParen,
    /// A closing parenthesis.
    RightParen,
    /// A field or call-path separator.
    Dot,
    /// A named field separator.
    Colon,
    /// A list item separator.
    Comma,
    /// A declaration or statement terminator.
    Semicolon,
    /// Assignment in a declaration.
    Assign,
    /// Logical disjunction.
    Or,
    /// Logical conjunction.
    And,
    /// Equality or inequality.
    Equality,
    /// Strict or inclusive comparison.
    Order,
    /// Logical negation.
    Not,
}

/// A source token with spelling and byte position.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Token<'source> {
    /// Lexical category.
    pub(super) kind: Kind,
    /// Original spelling, including string escapes or comment text.
    pub(crate) text: &'source str,
    /// UTF-8 byte offset.
    pub(crate) start: usize,
}

impl Token<'_> {
    /// Half-open UTF-8 byte range within the original source.
    pub(crate) fn span(self) -> Range<usize> {
        self.start..self.start + self.text.len()
    }

    /// Identify retained comment trivia without exposing lexical grammar to the formatter.
    pub(crate) fn is_comment(self) -> bool {
        self.kind == Kind::Comment
    }
}

/// Tokenize the input with longest matches for multi-character operators.
pub(super) fn lex(source: &str) -> Result<Vec<Token<'_>>, SourceError> {
    let bytes = source.as_bytes();
    let mut tokens = Vec::new();
    let mut cursor = 0;
    while cursor < bytes.len() {
        let start = cursor;
        let byte = bytes[cursor];
        let (kind, end) = match byte {
            b' ' | b'\n' | b'\r' | b'\t' | 0x0b | 0x0c => {
                cursor += 1;
                continue;
            }
            b'a'..=b'z' | b'A'..=b'Z' | b'_' => (
                Kind::Word,
                scan(bytes, start + 1, |byte| {
                    byte.is_ascii_alphanumeric() || byte == b'_'
                }),
            ),
            b'0'..=b'9' => (
                Kind::Integer,
                scan(bytes, start + 1, |byte| byte.is_ascii_digit()),
            ),
            b'"' => (Kind::String, string_end(source, start)?),
            b'/' if bytes.get(start + 1) == Some(&b'/') => {
                let end = scan(bytes, start + 2, |byte| byte != b'\n');
                // Keep the CR of a CRLF outside the comment's text and measured width.
                let comment = source[start..end].trim_end_matches('\r');
                (Kind::Comment, start + comment.len())
            }
            _ => symbol(&bytes[start..])
                .map(|(kind, width)| (kind, start + width))
                .ok_or_else(|| SourceError::at(source, start, "unexpected character"))?,
        };
        tokens.push(Token {
            kind,
            text: &source[start..end],
            start,
        });
        cursor = end;
    }
    Ok(tokens)
}

/// Advance across bytes accepted by a lexical predicate.
fn scan(bytes: &[u8], start: usize, predicate: impl Fn(u8) -> bool) -> usize {
    start
        + bytes[start..]
            .iter()
            .copied()
            .take_while(|byte| predicate(*byte))
            .count()
}

/// Find the closing quote and validate JSON escapes and characters.
fn string_end(source: &str, start: usize) -> Result<usize, SourceError> {
    let bytes = source.as_bytes();
    let mut cursor = start + 1;
    while cursor < bytes.len() {
        match bytes[cursor] {
            b'\\' => cursor += 2,
            b'"' => {
                let end = cursor + 1;
                return serde_json::from_str::<String>(&source[start..end])
                    .map(|_| end)
                    .map_err(|_| {
                        SourceError::new(
                            source,
                            start..end,
                            "MSPEC_LEXICAL",
                            "invalid JSON string literal",
                        )
                    });
            }
            _ => cursor += 1,
        }
    }
    Err(SourceError::new(
        source,
        start..source.len(),
        "MSPEC_LEXICAL",
        "unterminated string literal",
    ))
}

/// Decode the longest valid punctuation or operator.
fn symbol(bytes: &[u8]) -> Option<(Kind, usize)> {
    use Kind::*;
    match bytes {
        [b'|', b'|', ..] => Some((Or, 2)),
        [b'&', b'&', ..] => Some((And, 2)),
        [b'=' | b'!', b'=', ..] => Some((Equality, 2)),
        [b'<' | b'>', b'=', ..] => Some((Order, 2)),
        [byte, ..] => Some((
            match byte {
                b'{' => LeftBrace,
                b'}' => RightBrace,
                b'(' => LeftParen,
                b')' => RightParen,
                b'.' => Dot,
                b':' => Colon,
                b',' => Comma,
                b';' => Semicolon,
                b'=' => Assign,
                b'<' | b'>' => Order,
                b'!' => Not,
                _ => return None,
            },
            1,
        )),
        [] => None,
    }
}
