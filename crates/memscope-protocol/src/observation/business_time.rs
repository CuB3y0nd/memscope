//! Reported application reference time and its immutable source slots.

use serde::{Deserialize, Deserializer, Serialize};

/// Actual context associated with the task or operation that supplied it.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RequestContext {
    /// Reference time the application reports using.
    pub business_time: BusinessTime,
}

/// A date or precise timestamp used by the Target for business interpretation.
///
/// On an observation this is a claim. A verified view returns it only if the
/// authorized source fields support all reported components.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BusinessTime {
    /// Precise timestamp with an explicit UTC offset, if known.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "present_string"
    )]
    pub instant: Option<String>,
    /// Calendar date without an invented time of day.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "present_string"
    )]
    pub date: Option<String>,
    /// Timezone or offset from the actual input, if known.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "present_string"
    )]
    pub timezone: Option<String>,
    /// Exact original source and component fields supporting the claim.
    pub basis: BusinessTimeBasis,
}

/// Immutable identity of the observation and the particular input fields cited.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BusinessTimeBasis {
    /// Registered source that reported the evidence.
    pub source_id: String,
    /// Stable event identifier within that source.
    pub event_id: String,
    /// Mapping from each reported component to its original string value.
    pub fields: BusinessTimeFields,
}

/// Explicit JSON Pointers into the authorized original input.
///
/// Exactly the pointers for the reported components must be present. Each
/// pointer is nonempty and selects a string rather than the whole document.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BusinessTimeFields {
    /// Source field for the precise timestamp.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "present_string"
    )]
    pub instant: Option<String>,
    /// Source field for the calendar date.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "present_string"
    )]
    pub date: Option<String>,
    /// Source field for the timezone or offset.
    #[serde(
        default,
        skip_serializing_if = "Option::is_none",
        deserialize_with = "present_string"
    )]
    pub timezone: Option<String>,
}

/// Treat omission as optional and require a string when the key is present.
fn present_string<'de, D: Deserializer<'de>>(deserializer: D) -> Result<Option<String>, D::Error> {
    String::deserialize(deserializer).map(Some)
}
