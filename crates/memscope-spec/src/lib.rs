//! Canonical MemSpec source, formatting, and pure rule evaluation.

mod format;
mod rules;
mod syntax;

pub use format::format_source;
pub use rules::{
    CompileEnvironment, CompiledRule, Evaluation, EvaluationContext, EvaluationError,
    EvaluationStep, MutationEvidence, SemanticJudgment, SemanticRequest, SemanticText, TextSlots,
    compile_source,
};
pub use syntax::{MAX_SOURCE_BYTES, SourceError};
