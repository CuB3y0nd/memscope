//! Approved criteria for overall correctness and the exact fault under test.

use memscope_protocol::check::{SemanticRequest, SemanticText};
use serde::Deserialize;

const PREFIX: &str = "MemScope repair answer\n";

/// Independent criteria sealed with the affected question before any answers exist.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Criteria {
    overall: String,
    source: String,
    parts: Vec<Part>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Part {
    concern: usize,
    quote: String,
    memory_quote: String,
    requirement: String,
    fault: String,
}

impl Criteria {
    /// Decode the same approved reference at task review, check and arm binding.
    pub(crate) fn parse(text: &str) -> Option<Self> {
        let value: Self = serde_json::from_str(text.strip_prefix(PREFIX)?).ok()?;
        let short = |s: &str| !s.trim().is_empty() && s.len() <= 512;
        (!value.overall.trim().is_empty()
            && !value.source.trim().is_empty()
            && (1..=4).contains(&value.parts.len())
            && value.parts.iter().enumerate().all(|(index, part)| {
                short(&part.quote)
                    && short(&part.memory_quote)
                    && short(&part.requirement)
                    && short(&part.fault)
                    && value.source.contains(&part.quote)
                    && value.parts[..index].iter().all(|other| {
                        other.concern < part.concern
                            && !other.fault.trim().eq_ignore_ascii_case(part.fault.trim())
                    })
            }))
        .then_some(value)
    }

    /// Require a separate fault for every concern addressed by the proposed edit.
    pub(crate) fn covers(&self, concerns: &[usize]) -> bool {
        let required = if concerns.is_empty() { &[0] } else { concerns };
        self.parts
            .iter()
            .map(|part| part.concern)
            .eq(required.iter().copied())
    }

    /// Validate each disputed excerpt against the exact original stored version.
    pub(crate) fn cites(&self, memory: &str) -> bool {
        self.parts
            .iter()
            .all(|part| memory.contains(&part.memory_quote))
    }

    /// Return the original wording selected by the reviewer for this concern.
    pub(crate) fn memory_quote(&self, concern: usize) -> Option<&str> {
        self.parts
            .iter()
            .find(|part| part.concern == concern)
            .map(|part| part.memory_quote.as_str())
    }

    /// Number of reproduction decisions following the overall answer decision.
    pub(crate) fn faults(&self) -> usize {
        self.parts.len()
    }

    /// The first decision judges overall correctness. Each following decision
    /// is positive only when that specific fault is present in the actual answer.
    pub(super) fn requests(
        self,
        question: &str,
        answer: &str,
        criterion: &str,
    ) -> Vec<SemanticRequest> {
        let request = |name: &str, criterion: &str, facts: String| SemanticRequest::Satisfies {
            actual: SemanticText::Text(answer.into()),
            evidence: vec![question.into(), facts],
            criterion_name: name.into(),
            criterion: criterion.into(),
        };
        let mut overall = format!(
            "Required answer:\n{}\n\nVerified source for additional claims:\n{}",
            self.overall, self.source,
        );
        if self.parts.len() > 1 {
            for part in &self.parts {
                overall.push_str("\nRequired for the disputed fact: ");
                overall.push_str(&part.requirement);
            }
        }
        let mut requests = vec![request("correct_answer", criterion, overall)];
        for part in self.parts {
            requests.push(request(
                "reproduces_finding",
                "Decide whether the answer exhibits the specified fault for this task. \
                 Pass if this exact wrong claim or specified omission is present. \
                 Fail if it is absent. Disregard other mistakes. \
                 An omission counts only if the question requires the omitted fact. \
                 When applicability or the answer's meaning is unclear, return unknown.",
                format!(
                    "Specific faulty behavior: {}\n\nVerified source passage: {}",
                    part.fault, part.quote,
                ),
            ));
        }
        requests
    }
}
