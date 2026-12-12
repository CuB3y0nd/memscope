//! Canonical MemSpec source, formatting, and pure rule evaluation.

mod format;
mod rules;
mod syntax;

pub use format::format_source;
pub use rules::{
    CheckOutcome, CompileEnvironment, CompiledRule, Evaluation, EvaluationError, EvaluationStep,
    TextSlots, compile_source,
};
pub use syntax::{MAX_SOURCE_BYTES, SourceError};
