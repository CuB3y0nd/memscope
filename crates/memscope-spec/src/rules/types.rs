//! MSL expression types extend the fixed observation views with local declarations,
//! integer inference and nested projections.

pub(super) use memscope_protocol::{
    OBSERVATION_EVENT_KINDS as SUBJECTS, observation_enum_members as enum_members,
};
use memscope_protocol::{ObservationField, ObservationType};

/// Keywords are checked by the parser. Built-in type and namespace names cannot be rebound.
pub(super) fn reserved(name: &str) -> bool {
    ObservationType::is_name(name)
        || matches!(
            name,
            "facts" | "content" | "obs" | "semantic" | "Collection" | "Criterion"
        )
}

/// A checked expression type before any runtime evidence resolution.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) enum Type {
    /// A domain value with the same type as the corresponding observation field.
    Field(ObservationType),
    /// Integer literal before comparison context assigns a width.
    Literal(u64),
    /// Fixed same-file criterion.
    Criterion,
    /// One typed element per original slot, regardless of coverage.
    Collection(Box<Self>),
}

impl Type {
    /// Lift an element type into a slot-preserving collection.
    pub(super) fn collection(self) -> Self {
        Self::Collection(Box::new(self))
    }

    /// Scalars and resolved identities admit equality. An entire captured
    /// value, structured object or collection cannot be compared at once.
    pub(super) fn supports_equality(&self) -> bool {
        use ObservationType::{Bool, ContentRef, Enum, Reference, Text};
        self.supports_ordering()
            || matches!(
                self,
                Self::Field(Bool | Text | Enum(_) | Reference(_) | ContentRef)
            )
    }

    /// Ordering never coerces a string, enum, or reference to an ordered value.
    pub(super) fn supports_ordering(&self) -> bool {
        use ObservationType::{Float, Int, Timestamp, UInt};
        matches!(self, Self::Field(Int | UInt | Float | Timestamp))
    }

    /// Check a semantic input without constructing a temporary collection.
    pub(super) fn is_text_collection(&self) -> bool {
        matches!(self, Self::Collection(element) if **element == Self::Field(ObservationType::Text))
    }

    /// Only the protocol defines fields on resolved observations.
    pub(super) fn field(&self, name: &str) -> Option<Self> {
        let Self::Field(parent) = self else {
            return None;
        };
        Some(match parent.field(name)? {
            ObservationField::Value(ty) => Self::Field(ty),
            ObservationField::Collection(ty) => Self::Field(ty).collection(),
        })
    }
}
