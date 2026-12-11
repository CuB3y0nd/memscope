//! Canonical MemSpec source syntax and formatting.

mod format;
mod syntax;

pub use format::format_source;
pub use syntax::{MAX_SOURCE_BYTES, SyntaxError};
