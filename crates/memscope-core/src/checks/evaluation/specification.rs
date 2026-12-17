//! Adapt the compiler evaluator to the shared check workflow.

use memscope_protocol::{ApprovedReference, Observation, ObservationEvent, SemanticJudgment};
use memscope_spec::{CompiledRule, EvaluationContext, EvaluationStep, TextSlots};

use super::{Decision, Evidence, Selection};
use crate::checks::administration::{Binding, RuleError};

/// Evaluate in memory over one authorized frozen context. No provider is called here.
pub(super) fn evaluate(
    rule: &CompiledRule,
    selection: &Selection,
    approved: &Binding,
    observation: &Observation,
    data: Option<&ApprovedReference>,
    evidence: &Evidence<'_>,
    judgments: &[SemanticJudgment],
) -> Result<Decision, RuleError> {
    let texts = data.map(|value| {
        value
            .texts
            .iter()
            .map(|text| Some(text.as_str()))
            .collect::<Vec<_>>()
    });
    let members = evidence
        .snapshot
        .as_ref()
        .map(|items| items.iter().map(Option::as_deref).collect::<Vec<_>>());
    let fragments = evidence
        .context
        .as_ref()
        .map(|items| items.iter().copied().map(Some).collect::<Vec<_>>());
    let subject = (!matches!(&observation.payload, ObservationEvent::ContextUse { .. })
        || evidence.context.is_some())
    .then_some((selection.subject.source_id.as_str(), observation));
    let evaluated = rule.evaluate(EvaluationContext {
        subject,
        reference: texts.as_deref().map(|items| TextSlots {
            items,
            complete: true,
        }),
        recall_complete: evidence.recall_complete,
        snapshot: members.as_deref().map(|items| {
            (
                &selection.subject,
                TextSlots {
                    items,
                    complete: true,
                },
            )
        }),
        memory_context: fragments.as_deref().map(|items| TextSlots {
            items,
            complete: true,
        }),
        fact_supply_verified: approved.fact_supply_verified,
        frozen_requests: !judgments.is_empty(),
        judgments,
    })?;
    let mut gaps = Vec::new();
    if evaluated.steps.contains(&EvaluationStep::BudgetExhausted) {
        gaps.push("The rule exhausted its local evaluation budget.".into());
    }
    if evaluated
        .steps
        .contains(&EvaluationStep::UnreviewedPredicate)
    {
        gaps.push("A required predicate was outside the admitted review batch.".into());
    }
    Ok(Decision {
        outcome: evaluated.outcome,
        requirements: evaluated.requirements,
        semantic_requests: evaluated.semantic_requests,
        gaps,
    })
}
