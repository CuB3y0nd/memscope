//! Pure analysis of source supplied by an authorized rules editor.

use memscope_protocol::{
    SourceAnalysis, SourceDeclaration, SourceDiagnostic, SourceDocument, SourceEnvironment,
};
use memscope_spec::{
    CompileEnvironment, CompiledRule, MAX_SOURCE_BYTES, SourceError, compile_source, format_source,
};
use sha2::{Digest, Sha256};

use super::RuleError;
use super::administration::{subject_scope, supports_continuous};

/// Verify the byte budget before processing, digesting or storing source.
pub(super) fn validate_source(source: &str) -> Result<(), RuleError> {
    if source.len() > MAX_SOURCE_BYTES {
        return Err(RuleError::Invalid);
    }
    Ok(())
}

/// A lowercase SHA-256 fingerprint for exact source and review preconditions.
pub(super) fn digest(bytes: &[u8]) -> String {
    Sha256::digest(bytes)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

/// Project the exact compiler contract without requiring a successful parse.
pub(super) fn environment() -> SourceEnvironment {
    let environment = CompileEnvironment::CURRENT;
    SourceEnvironment {
        language: environment.language.to_owned(),
        observation_types: environment.observation_types,
        primitives: environment.primitives,
    }
}

/// Run the same static compiler or formatter used by the owner CLI.
/// The response refers only to the submitted buffer and type environment.
pub(super) fn analyze(
    document: &SourceDocument,
    format: bool,
) -> Result<SourceAnalysis, RuleError> {
    validate_source(&document.source)?;
    let mut result = SourceAnalysis {
        version: document.version,
        digest: digest(document.source.as_bytes()),
        environment: environment(),
        declarations: Vec::new(),
        diagnostic: None,
        formatted: None,
    };
    if format {
        match format_source(&document.source) {
            Ok(formatted) => result.formatted = Some(formatted),
            Err(error) => result.diagnostic = Some(diagnostic(error)),
        }
    } else {
        match compile_source(&document.source) {
            Ok(rules) => result.declarations = rules.iter().map(declaration).collect(),
            Err(error) => result.diagnostic = Some(diagnostic(error)),
        }
    }
    Ok(result)
}

fn diagnostic(error: SourceError) -> SourceDiagnostic {
    SourceDiagnostic {
        code: error.code.to_owned(),
        message: error.message.to_owned(),
        line: error.line,
        column: error.column,
        start: error.span.start,
        end: error.span.end,
    }
}

fn declaration(rule: &CompiledRule) -> SourceDeclaration {
    let source_kind = subject_scope(rule.subject()).map(|(_, kind)| kind.to_owned());
    // ContextUse requires a held approval managed by the local owner.
    let available =
        source_kind.is_some() && rule.subject() != "ContextUse" && rule.supports_local_check();
    SourceDeclaration {
        name: rule.name().to_owned(),
        subject: rule.subject().to_owned(),
        parameter: rule.parameter().map(str::to_owned),
        continuous: available && supports_continuous(rule),
        available,
        source_kind,
        requires_fact_supply: rule.subject() == "Retrieval",
    }
}
