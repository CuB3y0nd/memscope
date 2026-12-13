//! Closed MSL primitive signatures and return-type narrowing.

use memscope_protocol::ObservationType;
use memscope_protocol::ObservationType::{
    Bool, Captured, ContentRef, Enum, Event, Text, Timestamp,
};

use super::types::Type::{Criterion, Field};
use super::{Node, Type, Value};

/// Static call layout. The only single-argument form is positional.
pub(super) struct Signature {
    /// Unique qualified name used by dependency summaries.
    pub name: &'static str,
    /// Exact parameter labels in signature order. Empty for a single positional argument.
    pub labels: &'static [&'static str],
    /// Type constraints over operands reordered to match the signature.
    pub result: fn(&[&Node]) -> Option<Type>,
}

/// The only allowed functions. No application code or registry is loaded during analysis.
pub(super) const PRIMITIVES: &[Signature] = &[
    Signature {
        name: "content.text",
        labels: &[],
        result: |args| matches!(args[0].ty, Field(Captured | ContentRef)).then_some(Field(Text)),
    },
    Signature {
        name: "facts.read_allowed",
        labels: &["principal", "memory", "time"],
        result: |args| {
            (args[0].ty == Field(ObservationType::PRINCIPAL_REF)
                && args[1].ty == Field(ObservationType::MEMORY_KEY)
                && args[2].ty == Field(Timestamp))
            .then_some(Field(Bool))
        },
    },
    Signature {
        name: "obs.events",
        labels: &["run", "kind"],
        result: |args| match args[1].value {
            Value::Member(kind)
                if args[0].ty == Field(ObservationType::RUN_ID)
                    && args[1].ty == Field(Enum("EventKind")) =>
            {
                Some(Field(Event(kind)).collection())
            }
            _ => None,
        },
    },
    Signature {
        name: "obs.inputs",
        labels: &[],
        result: |args| {
            (args[0].ty == Field(ObservationType::MEMORY_OBSERVATION)
                && args[0].path.as_deref() == Some("Mutation.payload.changes[].after[]"))
            .then(|| Field(Text).collection())
        },
    },
    Signature {
        name: "obs.memories",
        labels: &[],
        result: |args| {
            (args[0].ty == Field(ObservationType::SNAPSHOT_REF))
                .then(|| Field(ObservationType::MEMORY_OBSERVATION).collection())
        },
    },
    Signature {
        name: "semantic.entails",
        labels: &["premises", "claim"],
        result: |args| {
            ((args[0].ty == Field(Text) || args[0].ty.is_text_collection())
                && args[1].ty == Field(Text))
            .then_some(Field(Bool))
        },
    },
    Signature {
        name: "semantic.satisfies",
        labels: &["actual", "evidence", "criterion"],
        result: |args| {
            ((args[0].ty == Field(Text) || args[0].ty.is_text_collection())
                && args[1].ty.is_text_collection()
                && args[2].ty == Criterion)
                .then_some(Field(Bool))
        },
    },
];
