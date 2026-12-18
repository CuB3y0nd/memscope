//! Compose a single independently reviewable claim from the exact supplying request.

use crate::evidence::extraction::{InputRole, WriteEvidence};
use memscope_protocol::check::{CheckQuestion, SemanticRequest, SemanticText};

/// Preserve original section names for review and preview without changing slot identity.
pub(super) fn label(role: InputRole) -> &'static str {
    match role {
        InputRole::Summary => "Summary",
        InputRole::RecentMessages => "Last k Messages",
        InputRole::RecentMemories => "Recently Extracted Memories",
        InputRole::ExistingMemories => "Existing Memories",
        InputRole::Conversation => "New Messages",
        InputRole::ObservationDate => "Observation Date",
    }
}

/// Request one judgment for one confirmed write. Keep duplicate occurrences in place.
pub(super) fn request(question: &CheckQuestion, inputs: &WriteEvidence) -> SemanticRequest {
    let premises = inputs
        .slots
        .iter()
        .map(|slot| format!("{}:\n{}", label(slot.role), slot.text))
        .collect();
    match question {
        CheckQuestion::Preset => SemanticRequest::Entails {
            premises: SemanticText::Collection(premises),
            claim: inputs.claim.clone(),
        },
        CheckQuestion::Custom { text } => SemanticRequest::Satisfies {
            actual: SemanticText::Text(inputs.claim.clone()),
            evidence: premises,
            criterion_name: "source_fidelity".into(),
            criterion: text.clone(),
        },
    }
}
