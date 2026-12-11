//! Journal commit positions used to select retained evidence.

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

/// An inclusive position in Journal commit order.
///
/// The wire form is a canonical nonnegative decimal string bounded by
/// PostgreSQL's signed `bigint` range. A caller's authorized read determines
/// whether the requested position is available.
#[derive(Clone, Copy, Debug, Deserialize, Eq, JsonSchema, PartialEq, Serialize)]
#[serde(try_from = "String", into = "String")]
#[schemars(with = "String")]
pub struct JournalPosition(i64);

impl JournalPosition {
    /// Returns the validated position for use in Journal queries.
    #[must_use]
    pub fn get(self) -> i64 {
        self.0
    }
}

impl TryFrom<String> for JournalPosition {
    type Error = &'static str;

    fn try_from(value: String) -> Result<Self, Self::Error> {
        let position: i64 = value
            .parse()
            .map_err(|_| "expected a nonnegative bigint string")?;
        if position < 0 || position.to_string() != value {
            return Err("expected a canonical nonnegative decimal string");
        }
        Ok(Self(position))
    }
}

impl From<JournalPosition> for String {
    fn from(position: JournalPosition) -> Self {
        position.0.to_string()
    }
}
