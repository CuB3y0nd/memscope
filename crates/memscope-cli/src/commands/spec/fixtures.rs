//! Exercise compiled rule behavior on frozen, local evidence fixtures.

use std::error::Error;
use std::fs;
use std::path::Path;

use memscope_protocol::{CheckOutcome, Observation};
use memscope_spec::{EvaluationContext, SemanticJudgment, TextSlots, compile_source};
use serde::Deserialize;
use serde_json::json;

use crate::commands::input::read_json;

use super::{has_source_extension, read_source};

/// One selected declaration and the independent data supplied by the operator.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Fixture {
    /// Exact rule name within the selected source file.
    rule: String,
    /// Original event and collection coverage, if the actual recall was recorded.
    subject: Option<RecordedSubject>,
    /// Named collection already bound to the selected rule by the fixture author.
    reference: Option<IndependentInput>,
    /// The underlying obligation was independently verified for empty actual evidence.
    #[serde(default)]
    fact_supply_verified: bool,
    /// Already verified semantic values available for this one fixture.
    #[serde(default)]
    judgments: Vec<SemanticJudgment>,
    /// Independently expected language outcome for a conformance fixture.
    expected: Option<CheckOutcome>,
}

/// An actual retrieval under its registered source and known recall coverage.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RecordedSubject {
    /// Registered Backend Adapter that recorded the native result.
    source_id: String,
    /// Original observation from the authorized frozen evidence.
    observation: Observation,
    /// Whether the observation accounts for the whole native response.
    #[serde(default)]
    recall_complete: bool,
}

/// An ordered, independently bound input in the authorized evidence fixture.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct IndependentInput {
    /// Text at each known position, retaining null for unavailable positions.
    texts: Vec<Option<String>>,
    /// Whether there are any unobserved positions beyond these.
    complete: bool,
}

/// Evaluate one frozen fixture without consulting or modifying the Journal.
///
/// Reports the rule revision, resolved subject, outcome and any complete
/// semantic requests still awaiting independent judgment. Requests contain
/// the actual evidence and belong in the private evaluator environment.
///
/// # Errors
///
/// Rejects invalid source or fixture, unsupported subjects and expressions,
/// parameter mismatch, and a result that differs from the expected value.
pub(in crate::commands) fn run(file: &Path, fixtures: &Path) -> Result<(), Box<dyn Error>> {
    if !has_source_extension(file) || !fs::symlink_metadata(file)?.is_file() {
        return Err("expected one regular .mspec file".into());
    }
    let source = read_source(file)?;
    let fixture: Fixture = read_json(fixtures)?;
    let rule = compile_source(&source)?
        .into_iter()
        .find(|rule| rule.name() == fixture.rule)
        .ok_or("fixture rule was not declared in the source")?;
    if fixture.reference.is_some() && rule.parameter().is_none() {
        return Err("fixture provides a reference for a rule without a parameter".into());
    }
    let texts = fixture
        .reference
        .as_ref()
        .map(|input| input.texts.iter().map(Option::as_deref).collect::<Vec<_>>());
    let slots = fixture
        .reference
        .as_ref()
        .zip(texts.as_deref())
        .map(|(input, items)| TextSlots {
            items,
            complete: input.complete,
        });
    let subject = fixture
        .subject
        .as_ref()
        .map(|subject| (subject.source_id.as_str(), &subject.observation));
    let result = rule.evaluate(EvaluationContext {
        memory_context: None,
        mutation: None,
        subject,
        reference: slots,
        snapshot: None,
        recall_complete: fixture
            .subject
            .as_ref()
            .is_some_and(|event| event.recall_complete),
        fact_supply_verified: fixture.fact_supply_verified,
        frozen_requests: false,
        judgments: &fixture.judgments,
    })?;
    let environment = rule.environment();
    let source_digest = rule
        .source_digest()
        .iter()
        .fold(String::new(), |mut text, byte| {
            use std::fmt::Write as _;
            let _ = write!(text, "{byte:02x}");
            text
        });
    println!(
        "{}",
        json!({
            "rule": rule.name(),
            "source_digest": source_digest,
            "language": environment.language,
            "observation_types": environment.observation_types,
            "primitives": environment.primitives,
            "subject": result.evidence,
            "outcome": result.outcome,
            "requirements": result.requirements,
            "semantic_requests": result.semantic_requests,
        })
    );
    if fixture
        .expected
        .is_some_and(|value| value != result.outcome)
    {
        return Err("rule outcome differs from the independent fixture expectation".into());
    }
    Ok(())
}
