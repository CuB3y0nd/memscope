//! Exercise compiled rule behavior on frozen, local evidence fixtures.

use std::error::Error;
use std::fs::{self, File};
use std::io::{self, Read};
use std::path::Path;

use memscope_protocol::{CheckOutcome, Observation};
use memscope_spec::{SatisfactionJudgment, TextSlots, compile_source};
use serde::Deserialize;
use serde_json::json;

use super::{has_source_extension, read_source};

/// Maximum JSON size of this local fixture reader, including observations and decisions.
const MAX_FIXTURE_BYTES: u64 = 256 * 1024;

/// One selected declaration and the independent data supplied by the operator.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Fixture {
    /// Exact rule name within the selected source file.
    rule: String,
    /// Original event and collection coverage, if the actual recall was recorded.
    subject: Option<RecordedRetrieval>,
    /// Named collection already bound to the selected rule by the fixture author.
    input: Option<IndependentInput>,
    /// Already verified semantic values available for this one fixture.
    #[serde(default)]
    judgments: Vec<SatisfactionJudgment>,
    /// Independently expected language outcome for a conformance fixture.
    expected: Option<CheckOutcome>,
}

/// An actual retrieval under its registered source and known recall coverage.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RecordedRetrieval {
    /// Registered Backend Adapter that recorded the native result.
    source_id: String,
    /// Original observation from the authorized frozen evidence.
    observation: Observation,
    /// Whether the observation accounts for the whole native response.
    complete: bool,
}

/// An ordered, independently bound input in the authorized evidence fixture.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct IndependentInput {
    /// Declared parameter name.
    parameter: String,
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
    let fixture = read_fixture(fixtures)?;
    let rule = compile_source(&source)?
        .into_iter()
        .find(|rule| rule.name() == fixture.rule)
        .ok_or("fixture rule was not declared in the source")?;
    if rule.subject() != "Retrieval" {
        return Err("offline fixtures currently support Retrieval rules".into());
    }
    if let Some(input) = fixture.input.as_ref()
        && rule.parameter() != Some(input.parameter.as_str())
    {
        return Err("fixture input does not match the declared parameter".into());
    }
    let texts = fixture
        .input
        .as_ref()
        .map(|input| input.texts.iter().map(Option::as_deref).collect::<Vec<_>>());
    let slots = fixture
        .input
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
    let complete = fixture.subject.as_ref().is_some_and(|event| event.complete);
    let result = rule.evaluate_retrieval(subject, complete, slots, &fixture.judgments)?;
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

/// Read a single bounded fixture. A dash consumes the isolated caller's stdin.
fn read_fixture(path: &Path) -> Result<Fixture, Box<dyn Error>> {
    let mut data = Vec::new();
    if path == Path::new("-") {
        io::stdin()
            .lock()
            .take(MAX_FIXTURE_BYTES + 1)
            .read_to_end(&mut data)?;
    } else {
        if !fs::symlink_metadata(path)?.is_file() {
            return Err("expected one regular fixture file".into());
        }
        File::open(path)?
            .take(MAX_FIXTURE_BYTES + 1)
            .read_to_end(&mut data)?;
    }
    if data.len() as u64 > MAX_FIXTURE_BYTES {
        return Err("fixture exceeds 256 KiB".into());
    }
    Ok(serde_json::from_slice(&data)?)
}
