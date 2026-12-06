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
    /// Context observed in a serialized request sent by a task.
    ContextUse {
        /// Source-local task identity.
        run_id: String,
        /// Exact context observed at the model client, when captured.
        fragment: Option<String>,
        /// Recall slot reported by the producer, pending Journal verification.
        retrieval: Option<RecallSlot>,
    },
    /// Structured result returned by the reference support task.
    TaskResult {
        /// Source-local task identity.
        run_id: String,
        /// Model that supplied the decision.
        model: String,
        /// Structured decision observed in the model response.
        decision: SupportDecision,
    },
}

impl ObservationEvent {
    /// Returns the owning task for observations that require schema version two.
    #[must_use]
    pub fn run_id(&self) -> Option<&str> {
        match self {
            Self::ContextUse { run_id, .. } | Self::TaskResult { run_id, .. } => Some(run_id),
            _ => None,
        }
    }
}

/// The exact recall slot reported as the source of an observed fragment.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RecallSlot {
    /// Source-local retrieval event UUID.
    pub event_id: String,
    /// Zero-based position in the original native response.
    pub position: u8,
    /// Native memory identity observed at that position.
    pub native_id: String,
}

/// The recorded model output for the reference support decision.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SupportDecision {
    /// Whether the model returned that the customer was eligible.
    pub eligible: bool,
    /// Reason returned by the model.
    pub reason: SupportReason,
}

/// Recognized reasons in the support model's structured response.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SupportReason {
    /// The model said the plan included the requested support.
    IncludedInPlan,
    /// The model said the request was outside the plan.
    OutsidePlan,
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
