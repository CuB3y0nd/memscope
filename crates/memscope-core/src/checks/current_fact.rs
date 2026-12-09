//! Registered inputs and exact comparison for a current fact.

use jiff::Timestamp;
use memscope_protocol::{ObservationEvent, TaskOutcome};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use super::{CheckError, CheckOutcome};
use crate::valid_source_id;

/// One independently approved fact and the rule that checks it against a task.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CurrentFactSpecification {
    /// Stable name of the approved Memory Specification.
    pub(super) id: String,
    /// Immutable revision of the specification and rule definition.
    pub(super) version: u32,
    /// Stable name of the registered rule within the specification.
    pub(super) rule_id: String,
    /// Execution Hook authorized to supply this rule's subject evidence.
    pub(super) source_id: String,
    /// Operator or authority that approved the specification.
    approved_by: String,
    /// Top-level output field carrying the subject's exact identity.
    entity_field: String,
    /// Expected identity of the entity whose state is checked.
    entity: String,
    /// Top-level output field carrying the claim about the entity's state.
    state_key: String,
    /// Independently sourced business fact and its period of applicability.
    pub(super) fact: Fact,
}

/// An independently approved business fact for one effective interval.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Fact {
    /// Authority record and immutable revision used to establish the fact.
    pub(super) reference: FactReference,
    /// Exact effective instant, included in the interval.
    effective_from: String,
    /// First instant outside the interval, if established.
    effective_until: Option<String>,
    /// Authorized expected value from the independent record.
    value: FactValue,
}

/// Independently approved scalar with an exact, coercion-free comparison.
#[derive(Deserialize, Serialize)]
#[serde(untagged)]
enum FactValue {
    Boolean(bool),
    Integer(i64),
    Text(String),
}

impl FactValue {
    /// Compare like types. Unsupported or differently typed claims are inconclusive.
    fn agrees_with(&self, claim: &Value) -> Option<bool> {
        match self {
            Self::Boolean(value) => claim.as_bool().map(|actual| actual == *value),
            Self::Integer(value) => claim.as_i64().map(|actual| actual == *value),
            Self::Text(value) => claim.as_str().map(|actual| actual == value),
        }
    }
}

/// An immutable reference to an independently approved fact.
#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FactReference {
    /// Identifier of the independent authority record.
    pub id: String,
    /// Exact revision in the authority's version scheme.
    pub version: String,
}

/// Verified effective interval and the one approved specification that defines it.
pub(super) struct ApprovedRule<'spec> {
    /// Rule definition and immutable source fact.
    spec: &'spec CurrentFactSpecification,
    /// First instant in the effective interval.
    from: Timestamp,
    /// First instant outside the interval, when known.
    until: Option<Timestamp>,
}

/// The verdict and whether resolving it used the independent fact.
pub(super) struct Verdict {
    /// Result of comparing the exact claim and approved fact.
    pub(super) outcome: CheckOutcome,
    /// Human-readable reason, without duplicating evidence text.
    pub(super) explanation: &'static str,
    /// Whether the evidence included an applicable fact at the supplied instant.
    pub(super) used_fact: bool,
}

/// Validate bounded identifiers and parse the approved effective interval.
pub(super) fn validate(spec: &CurrentFactSpecification) -> Result<ApprovedRule<'_>, CheckError> {
    if spec.version == 0
        || !valid_source_id(&spec.id)
        || !valid_source_id(&spec.rule_id)
        || !valid_source_id(&spec.source_id)
        || ![
            &spec.approved_by,
            &spec.fact.reference.id,
            &spec.fact.reference.version,
        ]
        .into_iter()
        .all(|value| valid_text(value, 256))
        || ![&spec.entity_field, &spec.entity, &spec.state_key]
            .into_iter()
            .all(|value| valid_text(value, 128))
        || spec.entity_field == spec.state_key
    {
        return Err(CheckError::InvalidSpecification);
    }
    let from =
        parse_timestamp(&spec.fact.effective_from).ok_or(CheckError::InvalidSpecification)?;
    let until = spec
        .fact
        .effective_until
        .as_deref()
        .map(|value| {
            parse_timestamp(value)
                .filter(|until| *until > from)
                .ok_or(CheckError::InvalidSpecification)
        })
        .transpose()?;
    Ok(ApprovedRule { spec, from, until })
}

/// Parse a bounded business timestamp with an explicit UTC offset.
pub(super) fn parse_timestamp(value: &str) -> Option<Timestamp> {
    (value.len() <= 35 && value.as_bytes().get(10) == Some(&b'T'))
        .then(|| value.parse().ok())
        .flatten()
}

/// Require bounded nonempty evidence labels without control characters.
fn valid_text(value: &str, maximum: usize) -> bool {
    !value.trim().is_empty() && value.len() <= maximum && !value.chars().any(char::is_control)
}

impl ApprovedRule<'_> {
    /// Evaluate only the approved entity's supported inline output field.
    pub(super) fn evaluate(
        &self,
        observed: &ObservationEvent,
        as_of: Option<Timestamp>,
    ) -> Verdict {
        let inconclusive = |explanation| Verdict {
            outcome: CheckOutcome::Inconclusive,
            explanation,
            used_fact: false,
        };
        let ObservationEvent::TaskResult {
            outcome, output, ..
        } = observed
        else {
            return inconclusive("The Journal has no recorded task result at this boundary.");
        };
        if !matches!(outcome, TaskOutcome::Completed) {
            return inconclusive(
                "The task did not complete, so this rule has no completed claim to check.",
            );
        }
        let Some(output) = output else {
            return inconclusive("Inline structured task output is unavailable.");
        };
        if output
            .get(&self.spec.entity_field)
            .and_then(serde_json::Value::as_str)
            != Some(self.spec.entity.as_str())
        {
            return inconclusive("The recorded output does not identify the approved entity.");
        }
        let Some(claim) = output.get(&self.spec.state_key) else {
            return inconclusive("The approved state field is missing from the recorded output.");
        };
        let Some(is_equal) = self.spec.fact.value.agrees_with(claim) else {
            return inconclusive("The recorded value has a different or unsupported type.");
        };
        let Some(as_of) = as_of else {
            return inconclusive("The applicable business time is unknown.");
        };
        if as_of < self.from || self.until.is_some_and(|until| as_of >= until) {
            return inconclusive(
                "The approved fact has no coverage at the supplied business time.",
            );
        }
        Verdict {
            outcome: if is_equal {
                CheckOutcome::Satisfied
            } else {
                CheckOutcome::Violated
            },
            explanation: if is_equal {
                "The recorded claim agrees with the independently approved fact at this business time."
            } else {
                "The recorded claim conflicts with the independently approved fact at this business time."
            },
            used_fact: true,
        }
    }
}
