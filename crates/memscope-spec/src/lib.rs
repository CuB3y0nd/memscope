//! Canonical MemSpec source, formatting, and pure rule evaluation.

mod format;
mod manifest;
mod rules;
mod syntax;

pub use format::format_source;
pub use manifest::{ManifestCheck, ManifestError, check_manifest};
pub use rules::{
    CheckOutcome, CompileError, CompiledRule, Evaluation, EvaluationError, compile_source,
};
pub use syntax::{MAX_SOURCE_BYTES, SyntaxError};
