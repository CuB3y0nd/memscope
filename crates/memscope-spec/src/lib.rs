//! Canonical MemSpec source, formatting, and pure rule evaluation.

mod format;
mod rules;
mod syntax;

pub use format::format_source;
pub use rules::{
    CompileEnvironment, CompiledRule, Evaluation, EvaluationError, EvaluationStep,
    SatisfactionJudgment, SatisfactionRequest, TextSlots, compile_source,
};
pub use syntax::{MAX_SOURCE_BYTES, SourceError};
