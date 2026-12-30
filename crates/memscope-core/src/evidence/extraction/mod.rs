//! Reconstruct a committed write and its exact extraction input from the Journal.
//!
//! This projection serves checks, published excerpts and scoped investigation.
//! A verified call link proves the input set, not which sentence caused a write.

mod mem0;

use memscope_protocol::evidence::{ContentField, EventRef};
use serde::Serialize;
use sqlx::{FromRow, PgConnection, types::Json};

use crate::journal::{BackendObservation, BackendProfile};

/// A reader for a specific, qualified native request format.
type InputReader = fn(&str) -> Option<Vec<InputSlot>>;

impl BackendProfile {
    /// Advertise only profiles for which the same resolver can supply evidence.
    pub(crate) fn supports_write_sources(&self) -> bool {
        self.input_reader().is_some()
    }

    /// Resolve from the recorded deployment, never by guessing from the text.
    fn input_reader(&self) -> Option<InputReader> {
        if !self.observations.contains(&BackendObservation::Extract)
            || !self.observations.contains(&BackendObservation::Write)
        {
            return None;
        }
        match (self.adapter.as_str(), self.version.as_str()) {
            mem0::PROFILE => Some(mem0::inputs),
            _ => None,
        }
    }
}

/// Original input role, independent of the headings used by any one adapter.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
pub(crate) enum InputRole {
    /// Summary supplied to the extractor, with no independent truth claim.
    Summary,
    /// Earlier messages visible to the extractor in this request.
    RecentMessages,
    /// Previous extraction outputs carried into this request.
    RecentMemories,
    /// Previously stored memories selected as context by the backend.
    ExistingMemories,
    /// New interaction text submitted to this extraction.
    Conversation,
    /// Date used to interpret relative expressions in the submitted text.
    ObservationDate,
}

/// An unmodified field from the actual request, in its original order.
#[derive(Serialize)]
pub(crate) struct InputSlot {
    /// Provenance established by the qualified request grammar.
    pub(crate) role: InputRole,
    /// Exact original data without section headings or review formatting.
    pub(crate) text: String,
}

/// The immutable body and all applicable direct inputs for a selected write.
#[derive(Serialize)]
pub(crate) struct WriteEvidence {
    /// Source-local reference verified against this specific committed write.
    pub(crate) extraction: EventRef,
    /// Captured version text, independent of the extraction model's response.
    pub(crate) claim: String,
    /// Preserve repeats. Sequence numbers in reviews address this exact array.
    pub(crate) slots: Vec<InputSlot>,
}

impl WriteEvidence {
    /// Resolve the original contents without parsing any evaluation labels.
    pub(crate) fn source_text(&self, index: usize) -> Option<&str> {
        self.slots.get(index).map(|slot| slot.text.as_str())
    }

    /// Qualify new and recent conversation supplied to the same extraction.
    pub(crate) fn conversation(&self, index: usize) -> Option<(&str, ContentField)> {
        let slot = self.slots.get(index)?;
        let field = match slot.role {
            InputRole::Conversation => ContentField::ExtractionNewMessages,
            InputRole::RecentMessages => ContentField::ExtractionRecentMessages,
            _ => return None,
        };
        Some((&slot.text, field))
    }
}

/// Data still readable under its original extraction and write field owners.
#[derive(FromRow)]
struct RecordedInputs {
    extraction_event_id: String,
    stored_text: String,
    request_body: Option<String>,
    backend_profile: Json<BackendProfile>,
}

/// Read both ends of the verified relation within one authorized knowledge cut.
///
/// An unavailable body, unknown adapter or ambiguous request leaves the
/// observation intact and supplies no operands for a semantic decision.
pub(crate) async fn for_write(
    tx: &mut PgConnection,
    write: &EventRef,
    through: i64,
) -> Result<Option<WriteEvidence>, sqlx::Error> {
    let inputs = sqlx::query_as::<_, RecordedInputs>(
        "SELECT link.extraction_event_id, link.stored_text, link.request_body, source.backend_profile
           FROM reviewable_write_sources link
           JOIN journal_sources source ON source.source_id = link.source_id
          WHERE link.source_id = $1 AND link.write_event_id = $2
            AND link.extraction_position <= $3 AND link.write_position <= $3
            AND source.backend_profile IS NOT NULL",
    )
    .bind(&write.source_id)
    .bind(&write.event_id)
    .bind(through)
    .fetch_optional(tx)
    .await?;

    Ok(inputs.and_then(|inputs| {
        let read = inputs.backend_profile.input_reader()?;
        let slots = read(inputs.request_body.as_deref()?)?;
        Some(WriteEvidence {
            extraction: EventRef {
                source_id: write.source_id.clone(),
                event_id: inputs.extraction_event_id,
            },
            claim: inputs.stored_text,
            slots,
        })
    }))
}
