//! Independent reference material, provenance and applicability to a selected subject.

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use super::CheckRef;
use crate::evidence::EventRef;

/// Approved independent data that may be bound to more than one subject.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckInputDataRef {
    /// Core-assigned data identity.
    pub id: String,
    /// Exact positive decimal revision.
    pub revision: String,
}

/// Applicable independent reference for one check and observation.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CheckInputRef {
    /// Core-assigned subject binding identity, shared by its corrections.
    pub id: String,
    /// Exact positive decimal revision.
    pub revision: String,
}

/// Source of a human-supplied reference. Authority is resolved by Core.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum ReferenceSource {
    /// Authenticated independent statement where the approved policy permits it.
    Attestation {
        /// Optional attribution supplied by the actual approver.
        note: Option<String>,
    },
    /// Text from an already approved independent content owner.
    ExistingContent {
        /// Exact existing independent data revision.
        owner: CheckInputDataRef,
        /// Zero-based text position within that owner.
        slot: usize,
    },
    /// Original external text and a locator independently verified by the approver.
    Excerpt {
        /// Source, edition and locator sufficient to find the original.
        origin: String,
        /// Original text, preserved separately from any transformed reference.
        excerpt: String,
    },
}

/// Explicit approval of new text or reuse of a known independent revision.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum ReferenceInput {
    /// New independently supplied texts.
    New {
        /// Complete authorized ordered string array.
        texts: Vec<String>,
        /// Source with its original material or exact independent owner.
        source: ReferenceSource,
    },
    /// Existing approved independent data.
    Reuse {
        /// Core validates its check, scope and availability.
        data: CheckInputDataRef,
    },
}

/// Visible source metadata. Original material is owned within the reference.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum ReferenceProvenance {
    /// An explicitly identified independent approver's own statement.
    Attestation {
        /// Optional author-supplied source note.
        note: Option<String>,
    },
    /// Independently approved text at a fixed slot.
    ExistingContent {
        /// Original independent data revision.
        owner: CheckInputDataRef,
        /// Position in the original reference.
        slot: usize,
    },
    /// Independently checked external material.
    Excerpt {
        /// Location and version of the original text.
        origin: String,
    },
    /// Data approved by the independent benchmark loader.
    Benchmark {
        /// Location in the published dataset.
        sample_locator: String,
    },
}

/// Authorized reference content already stored by Core.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApprovedReference {
    /// Approved independent data revision eligible for explicit reuse.
    pub data: CheckInputDataRef,
    /// Actual text slots retained byte-for-byte.
    pub texts: Vec<String>,
    /// Visible provenance of the reference.
    pub source: ReferenceProvenance,
}

/// Current reference binding and visible independent text.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BoundReference {
    /// Exact binding precondition needed for a correction.
    pub input: CheckInputRef,
    /// Independently approved text and provenance.
    pub reference: ApprovedReference,
}

/// The actual cutoff of one independent benchmark annotation.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReferenceCutoff {
    /// Original number of eligible sessions.
    pub session_count: usize,
    /// Original time representation and precision, when supplied by the corpus.
    pub original_time: Option<String>,
}

/// Provenance from the qualified independent loader.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum LoaderSource {
    /// Original dataset artifact and exact annotation selection.
    Benchmark {
        /// Original pinned dataset revision.
        dataset_revision: String,
        /// SHA-256 of the input file checked by the loader.
        file_digest: String,
        /// Original sample identity.
        sample_locator: String,
        /// Exact annotation path within that sample.
        annotation_locator: String,
        /// Original history and clock boundary.
        cutoff: ReferenceCutoff,
        /// Approved deterministic conversion revision.
        conversion_version: String,
    },
}

/// Independent data can originate from a human approval or qualified loader.
#[derive(Debug, Deserialize, Serialize)]
#[serde(untagged)]
pub enum ImportSource {
    /// The same source types available in Run check.
    Human(ReferenceSource),
    /// Benchmark provenance is accepted only from the independent owner.
    Loader(LoaderSource),
}

/// Expected task entry for one prepared session in the selected scope.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PlannedTaskInput {
    /// Session assigned to this prepared attempt by its qualified launcher.
    pub session_id: String,
    /// Complete entry object expected at the application's task boundary.
    pub input: serde_json::Map<String, serde_json::Value>,
}

/// Planned input preparation or explicit binding to an actual observation.
#[derive(Debug, Deserialize, Serialize)]
#[serde(tag = "kind", deny_unknown_fields)]
pub enum ReferencePlacement {
    /// Freeze data for one planned subject before its execution.
    Planned {
        /// Actual plan slot or study locator.
        slot: String,
        /// Exact task-entry object fixed by a qualified, independently authorized launcher.
        /// A slot without an actual entry stays frozen until a qualified attempt is available.
        #[serde(skip_serializing_if = "Option::is_none")]
        task_input: Option<PlannedTaskInput>,
    },
    /// Bind independently approved data to an already captured subject.
    Subject {
        /// Actual event.
        subject: EventRef,
        /// Current binding on which the operator based this decision.
        #[serde(deserialize_with = "Option::deserialize")]
        expected_input: Option<CheckInputRef>,
        /// Explicit applicability confirmation for the actual event.
        confirm_applicability: bool,
        /// Explicitly preserve the existing input as a historical revision.
        #[serde(default)]
        replace_existing: bool,
    },
}

/// Freeze independent data without selecting a previously unselected subject.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ImportReference {
    /// Exact approval requiring an independent reference.
    pub check: CheckRef,
    /// Actual registered source within the approved check's scope.
    pub scope: String,
    /// Authorized ordered text slots.
    pub texts: Vec<String>,
    /// Retained independent source.
    pub source: ImportSource,
    /// Planned or already observed use of the reference.
    pub placement: ReferencePlacement,
    /// Exact retry identity.
    pub request_id: Uuid,
}

/// Frozen data and its actual subject binding, if one was requested.
#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ImportedReference {
    /// Approved immutable data revision.
    pub data: CheckInputDataRef,
    /// Applicable reference for the real subject, when supplied.
    pub input: Option<CheckInputRef>,
}
