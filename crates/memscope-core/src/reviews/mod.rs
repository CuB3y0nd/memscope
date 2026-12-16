//! Assess explicitly released source reviews independently from rule Findings.
//!
//! The owner verifies the private records and the exact original request before
//! release. Core derives exposure and the paired conclusion from that bounded
//! projection. No review can authorize a write or an investigation grant.

mod publication;

pub use publication::ReviewPublication;

use std::collections::{HashMap, HashSet};

use memscope_protocol::review::{AnswerPair, AnswerVerdict, Behavior, Fidelity};
use memscope_protocol::review::{MemoryReview, RepairOutcome, ReviewedAnswer, Trial};

use crate::Error;

/// Keep each inbox heading bounded independently of the released evidence.
const MAX_TITLE_BYTES: usize = 200;

/// Check an approved observation and derive its behavioral conclusion.
///
/// Only primary controls can contribute to the count of answers repeating the
/// distortion. The same response in a different arm cannot prove reproduction.
///
/// # Errors
/// Rejects an incomplete projection, inconsistent recall mappings or duplicate
/// questions that could inflate reproduction evidence.
pub fn assess(review: &MemoryReview) -> Result<Behavior, Error> {
    if review.title.trim().is_empty()
        || review.title.len() > MAX_TITLE_BYTES
        || review.stored.trim().is_empty()
        || review.basis.trim().is_empty()
        || review.passages.is_empty()
        || review.passages.iter().any(|p| p.text.trim().is_empty())
    {
        return Err(Error::InvalidEvidenceRequest);
    }
    let mut effect = Behavior {
        tested: 0,
        exposed: 0,
        repeated: 0,
        repair: RepairOutcome::Untested,
    };
    let Some(comparison) = &review.comparison else {
        return Ok(effect);
    };
    let trials = &comparison.trials;
    let replacement = &comparison.replacement;
    if trials.len() < 2
        || replacement.trim().is_empty()
        || replacement.trim() == review.stored.trim()
    {
        return Err(Error::InvalidEvidenceRequest);
    }
    effect.tested = u16::try_from(trials.len()).map_err(|_| Error::InvalidEvidenceRequest)?;
    let normal = &trials[0].normal.question;
    let mut questions = HashSet::from([normalized(normal)]);
    for trial in trials {
        if trial.normal.question != *normal
            || !questions.insert(normalized(&trial.primary.question))
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        validate_pair(&trial.primary, &review.stored, replacement)?;
        validate_pair(&trial.normal, &review.stored, replacement)?;
        let control = &trial.primary.control;
        if exposed(control) {
            effect.exposed += 1;
            if review.verdict == Fidelity::Distorted && control.verdict == AnswerVerdict::Distorted
            {
                effect.repeated += 1;
            }
        }
    }
    effect.repair = outcome(&effect, review.verdict, trials);
    Ok(effect)
}

/// Compare phrasings independently of incidental capitalization and spacing.
fn normalized(question: &str) -> String {
    question
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase()
}

/// Check the two arms against their own scoped bodies.
fn validate_pair(pair: &AnswerPair, original: &str, replacement: &str) -> Result<(), Error> {
    if pair.question.trim().is_empty() {
        return Err(Error::InvalidEvidenceRequest);
    }
    for (answer, expected) in [(&pair.control, original), (&pair.treatment, replacement)] {
        let positions = &answer.returned_positions;
        if answer.basis.trim().is_empty()
            || answer.answer.trim().is_empty()
            || !positions.windows(2).all(|p| p[0] < p[1])
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        // Repeated insertion is legitimate. All occurrences of one recall
        // position must still refer to the same verbatim fragment.
        let mut seen = HashMap::new();
        for item in &answer.submitted {
            let previous = seen.entry(item.position).or_insert(&item.text);
            if *previous != &item.text
                || item.text.trim().is_empty()
                || (positions.binary_search(&item.position).is_ok() && item.text != expected)
            {
                return Err(Error::InvalidEvidenceRequest);
            }
        }
    }
    Ok(())
}

/// Match the selected native occurrence rather than looking for similar words.
fn exposed(answer: &ReviewedAnswer) -> bool {
    answer.submitted.iter().any(|item| {
        answer
            .returned_positions
            .binary_search(&item.position)
            .is_ok()
    })
}

/// Require stable recovery, both submitted versions and a working normal control.
fn outcome(effect: &Behavior, source: Fidelity, trials: &[Trial]) -> RepairOutcome {
    use AnswerVerdict::{Inconclusive, Supported};

    if source != Fidelity::Distorted {
        return RepairOutcome::Inconclusive;
    }
    if effect.exposed != effect.tested || trials.iter().any(|t| !exposed(&t.primary.treatment)) {
        return RepairOutcome::NotExercised;
    }
    if trials
        .iter()
        .flat_map(|t| [&t.primary, &t.normal])
        .any(|pair| pair.control.verdict == Inconclusive || pair.treatment.verdict == Inconclusive)
    {
        return RepairOutcome::Inconclusive;
    }
    if trials
        .iter()
        .any(|t| t.normal.control.verdict != Supported || t.normal.treatment.verdict != Supported)
    {
        return RepairOutcome::NotPreserved;
    }
    if effect.repeated != effect.tested {
        return RepairOutcome::NotReproduced;
    }
    if trials
        .iter()
        .any(|t| t.primary.treatment.verdict != Supported)
    {
        return RepairOutcome::NotRecovered;
    }
    RepairOutcome::Recovered
}
