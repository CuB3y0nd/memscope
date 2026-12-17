//! Shared capture, evidence, and query contracts and the read-only observation types.

mod check;
mod coverage;
mod evidence;
mod experiment;
mod finding;
mod inspection;
mod observation;
mod sdk;
mod specification;

pub use check::{ApproveRegisteredCheck, CheckPreset, CheckQuestion, CheckTemplate};
pub use check::{
    ApprovedReference, BoundReference, CheckMode, CheckOutcome, CheckPreparation,
    CheckRegistration, CheckResult, CheckRule, CheckStatus, PrepareCheck, ReferenceInput,
    ReferenceProvenance, ReferenceSource, RuleExplanation, RuleInputDataRef, RuleInputRef, RuleRef,
    RunCheck,
};
pub use check::{
    ImportReference, ImportSource, ImportedReference, LoaderSource, PlannedTaskInput,
    ReferenceCutoff, ReferencePlacement,
};
pub use check::{SemanticJudgment, SemanticRequest, SemanticText};
pub use coverage::{CaptureCoverage, CaptureCoverageQuery, CaptureCoverageStatus};
pub use coverage::{CaptureGap, CaptureGapReason, ProducerSequence, RecordedCaptureGap};
pub use coverage::{RecordedRunGap, RunCaptureCoverage, RunGapReport, RunSourceCoverage};
pub use evidence::JournalPosition;
pub use evidence::{ContentField, ContentManifest, ContentPart, ContentRecord};
pub use evidence::{EventRef, Generation, MemoryKey, MemoryRef, NativeKey};
pub use evidence::{MemorySearch, MemorySearchHit, MemorySearchResults};
pub use evidence::{
    SnapshotArtifact, SnapshotBasis, SnapshotManifest, SnapshotReadback, SnapshotRecord,
};
pub use experiment::VerificationOutcome;
pub use experiment::{BehaviorGoal, ExperimentArm, ExperimentCheck, ExperimentRef};
pub use experiment::{
    ComparedAnswers, ComparedObservation, DemoRepairApproval, ExperimentReport, FindingExperiments,
    RecoveryEvidence,
};
pub use finding::{
    Finding, FindingDetail, FindingExplanation, FindingInbox, FindingInboxEntry, FindingMemoryUse,
    FindingRef, SourceExcerpt,
};
pub use inspection::{InspectEvidence, InspectRef, InspectSection};
pub use observation::{BusinessTime, BusinessTimeBasis, BusinessTimeFields, RequestContext};
pub use observation::{CapturedText, ExtractionInputs, MemoryAction};
pub use observation::{ContextMemory, MappingCoverage};
pub use observation::{EventBatch, Observation, ObservationEvent};
pub use observation::{MutationKind, NativeRecordTimes, NativeWrite, PreviousWrite};
pub use observation::{OBSERVATION_EVENT_KINDS, OBSERVATION_TYPES_VERSION};
pub use observation::{ObservationField, ObservationType, observation_enum_members};
pub use observation::{OperationInputs, OperationName, OperationStatus};
pub use observation::{PrincipalRef, TaskAuthentication, TaskOutcome, TaskOutput};
pub use observation::{RecallHit, RecallSlot};
pub use sdk::{ExecutionCapture, SdkBackend, SdkConnection, SdkExecution, SdkSource};
pub use specification::{
    ApproveRuleDraft, BindingSource, ManagedRule, ProposedBinding, RuleDraft, RuleDraftRef,
    RuleDraftSummary, RuleManagement, SaveRuleDraft, SourceAnalysis, SourceDeclaration,
    SourceDiagnostic, SourceDocument, SourceEnvironment,
};
