use serde::{Deserialize, Serialize};

/// A bounded batch from a registered observation source.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventBatch {
    /// Wire schema version.
    pub schema_version: u32,
    /// Observations in capture order within this batch.
    pub events: Vec<Observation>,
}

/// A frozen observation, which can be retried with the same identity and payload.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Observation {
    /// Source-local UUID assigned at capture.
    pub event_id: String,
    /// Native session associated with the operation, when known.
    pub session_id: Option<String>,
    /// Evidence captured at the existing operation boundary.
    pub payload: ObservationEvent,
}

/// Evidence supported by the reference Target's capture boundaries.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ObservationEvent {
    /// A confirmed native write and its observed text.
    Mutation {
        /// Native memory identity in the reporting source.
        native_id: String,
        /// Frozen text of the observed write.
        text: String,
    },
    /// Results returned by one native search.
    Retrieval {
        /// Query supplied to the native backend.
        query: String,
        /// Hits in their original returned order, including duplicates.
        hits: Vec<RecallHit>,
    },
    /// A producer reports observations it could not deliver.
    CaptureGap {
        /// Count of observations lost by the producer.
        dropped: u32,
    },
}

/// One actual recall slot with optional exact provenance from the Target.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecallHit {
    /// Native memory identity reported for this slot.
    pub native_id: String,
    /// Frozen text returned by the backend.
    pub text: String,
    /// Source-local confirmed write that the Target associated with this hit, if known.
    pub mutation_event_id: Option<String>,
}
