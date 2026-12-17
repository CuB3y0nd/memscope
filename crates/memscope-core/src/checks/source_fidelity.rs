//! Fixed check of whether a confirmed memory write preserves its recorded source.

#[cfg(test)]
mod tests;

use super::evaluation::Decision;
use super::mutation::DirectInputs;
use memscope_protocol::{
    CheckOutcome, CheckPreset, CheckQuestion, Observation, ObservationEvent, RuleExplanation,
    SemanticJudgment, SemanticRequest, SemanticText,
};

pub(super) const NAME: &str = "source_fidelity";
pub(super) const STATEMENT: &str = "Does the stored memory preserve the meaning, attribution, and qualifications of its verified sources without adding unsupported claims?";

/// Show the approved condition in the form and on each visible result.
pub(super) fn explanation(question: CheckQuestion) -> RuleExplanation {
    let statement = match &question {
        CheckQuestion::Preset => STATEMENT.to_owned(),
        CheckQuestion::Custom { text } => text.clone(),
    };
    RuleExplanation::Registered {
        statement,
        preset: CheckPreset::SourceFidelity,
        question,
    }
}

/// Submit a text predicate only once a confirmed write and its direct inputs are available.
pub(super) fn evaluate(
    question: &CheckQuestion,
    observation: &Observation,
    inputs: Option<&DirectInputs>,
    judgments: &[SemanticJudgment],
) -> Decision {
    if !matches!(
        observation.payload,
        ObservationEvent::Mutation {
            change: memscope_protocol::MutationKind::Write,
            ..
        }
    ) {
        return Decision::outcome(CheckOutcome::NotApplicable);
    }
    let Some(inputs) = inputs else {
        return Decision::outcome(CheckOutcome::Inconclusive);
    };
    let request = match question {
        CheckQuestion::Preset => SemanticRequest::Entails {
            premises: SemanticText::Collection(inputs.slots.clone()),
            claim: inputs.claim.clone(),
        },
        CheckQuestion::Custom { text } => SemanticRequest::Satisfies {
            actual: SemanticText::Text(inputs.claim.clone()),
            evidence: inputs.slots.clone(),
            criterion_name: NAME.into(),
            criterion: text.clone(),
        },
    };
    let Some(decision) = judgments
        .iter()
        .find(|judgment| judgment.request == request)
    else {
        let mut pending = Decision::outcome(CheckOutcome::Inconclusive);
        pending.semantic_requests.push(request);
        return pending;
    };
    let mut reviewed = Decision::outcome(match decision.holds {
        Some(true) => CheckOutcome::Satisfied,
        Some(false) => CheckOutcome::Violated,
        None => CheckOutcome::Inconclusive,
    });
    reviewed.requirements.push(decision.holds);
    reviewed
}
