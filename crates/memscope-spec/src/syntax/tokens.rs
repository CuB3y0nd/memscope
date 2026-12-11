//! Lexer for the sole MemSpec source dialect.

use super::SyntaxError;

/// Lexical category before checking contextual keywords.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum Kind {
    /// An ASCII identifier spelling or a keyword.
    Word,
    /// An integer or fixed decimal spelling.
    Number,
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
    /// An opening bracket.
    LeftBracket,
    /// A closing bracket.
    RightBracket,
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
    /// Addition.
    Add,
    /// Subtraction or unary negation.
    Minus,
    /// Logical negation.
    Not,
}

/// A source token with spelling and byte position.
#[derive(Clone, Copy)]
pub(crate) struct Token<'source> {
    /// Lexical category.
    pub(super) kind: Kind,
    /// Original spelling, including string escapes or comment text.
    pub(crate) text: &'source str,
    /// UTF-8 byte offset.
    pub(crate) start: usize,
}

impl Token<'_> {
    /// Identify retained comment trivia without exposing lexical grammar to the formatter.
    pub(crate) fn is_comment(self) -> bool {
        self.kind == Kind::Comment
    }
}

/// Tokenize the input with longest matches for multi-character operators.
pub(super) fn lex(source: &str) -> Result<Vec<Token<'_>>, SyntaxError> {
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
            b'0'..=b'9' => {
                let integer = scan(bytes, start + 1, |byte| byte.is_ascii_digit());
                let decimal = bytes.get(integer) == Some(&b'.')
                    && bytes.get(integer + 1).is_some_and(u8::is_ascii_digit);
                let end = if decimal {
                    scan(bytes, integer + 1, |byte| byte.is_ascii_digit())
                } else {
                    integer
                };
                (Kind::Number, end)
            }
            b'"' => (Kind::String, string_end(source, start)?),
            b'/' if bytes.get(start + 1) == Some(&b'/') => {
                let end = scan(bytes, start + 2, |byte| byte != b'\n');
                (Kind::Comment, end)
            }
            _ => symbol(&bytes[start..])
                .map(|(kind, width)| (kind, start + width))
                .ok_or_else(|| SyntaxError::at(source, start, "unexpected character"))?,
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
fn string_end(source: &str, start: usize) -> Result<usize, SyntaxError> {
    let bytes = source.as_bytes();
    let mut cursor = start + 1;
    while cursor < bytes.len() {
        match bytes[cursor] {
            b'\\' => cursor += 2,
            b'"' => {
                let end = cursor + 1;
                return serde_json::from_str::<String>(&source[start..end])
                    .map(|_| end)
                    .map_err(|_| SyntaxError::at(source, start, "invalid JSON string literal"));
            }
            _ => cursor += 1,
        }
    }
    Err(SyntaxError::at(
        source,
        start,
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
                b'[' => LeftBracket,
                b']' => RightBracket,
                b'.' => Dot,
                b':' => Colon,
                b',' => Comma,
                b';' => Semicolon,
                b'=' => Assign,
                b'<' | b'>' => Order,
                b'+' => Add,
                b'-' => Minus,
                b'!' => Not,
                _ => return None,
            },
            1,
        )),
        [] => None,
    }
}
