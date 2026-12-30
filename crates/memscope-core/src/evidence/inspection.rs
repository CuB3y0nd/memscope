//! Typed evidence views for callers that request metadata before content.

use memscope_protocol::check::CheckResult;
use memscope_protocol::coverage::RunCaptureCoverage;
use memscope_protocol::evidence::{ContentField, EventRef};
use memscope_protocol::evidence::{MemoryKey, MemoryRef, NativeKey};
use memscope_protocol::inspection::{
    InspectEvidence, InspectRef, InspectSection, MemoryDiffRequest,
};
use memscope_protocol::observation::BusinessTime;
use memscope_protocol::observation::NativeRecordTimes;
use memscope_protocol::observation::{MappingCoverage, ObservationEvent, TaskOutcome};
use serde::Serialize;

use super::content::inline_extraction_summaries;
use super::{ContentSummary, RunEvidence, VerifiedRecall, content_budget};
use crate::memory::{ObservedVersion, VersionDiff, VersionLineage};
use crate::{Error, Journal};

/// Evidence discovered through the local Journal and its registered read grant.
#[derive(Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum EvidenceDetail {
    /// Original identity and metadata of a captured event.
    Event {
        /// Resolved event.
        reference: EventRef,
        /// Recorded observation type.
        event_kind: &'static str,
        /// Committed Journal position of this event.
        position: String,
        /// UTC server receipt time.
        received_at: String,
        /// Related actual run, when recorded.
        run_id: Option<String>,
        /// The explicit extraction linked to this confirmed write within the
        /// same captured producer scope. It does not identify a decisive input.
        #[serde(skip_serializing_if = "Option::is_none")]
        related_extraction: Option<EventRef>,
        /// Owned content fields and the availability of their captured bytes.
        contents: Vec<ContentSummary>,
    },
    /// A bounded set of verified native version relations.
    MemoryLineage {
        /// The selected version.
        reference: MemoryRef,
        /// Captures and exact predecessor relationships at the same cut.
        lineage: VersionLineage,
    },
    /// Immutable memory version metadata.
    Memory {
        /// Resolved version with the complete native key.
        reference: MemoryRef,
        /// Event that originally recorded the version.
        captured_by: EventRef,
        /// Observed native creation and modification times, when supplied.
        native_times: Option<NativeRecordTimes>,
        /// Direct predecessor only when the original native evidence established it.
        previous: Option<MemoryRef>,
        /// UTF-8 length as decimal text, unavailable when the body is absent.
        byte_length: Option<String>,
    },
    /// An immutable check returned through the same public projection as HTTP.
    Check {
        /// The selected result, including its fixed subject and knowledge cut.
        result: CheckResult,
    },
    /// Observed task boundaries and recorded model and recall calls.
    Run {
        /// Actual task identity in the registered Target.
        run_id: String,
        /// Entry event, when captured.
        start: Option<EventRef>,
        /// Business time verified from the associated task entry.
        #[serde(skip_serializing_if = "Option::is_none")]
        business_time: Option<Box<BusinessTime>>,
        /// Actual model request records in Journal receipt order.
        contexts: Vec<ContextEvidence>,
        /// Earlier observed model request records were outside the result limit.
        contexts_truncated: bool,
        /// Actual tool call events in observed receipt order.
        tools: Vec<EventRef>,
        /// Earlier tool call evidence is outside the result limit.
        tools_truncated: bool,
        /// Terminal event and outcome, when captured.
        result: Option<TerminalEvidence>,
        /// Actual lookup events in the Journal.
        recalls: Vec<EventRef>,
        /// Earlier observed lookup events were outside the result limit.
        recalls_truncated: bool,
        /// Task and source coverage at the cut used for the returned evidence.
        coverage: RunCaptureCoverage,
    },
    /// One explicitly requested, event-owned UTF-8 content chunk.
    EventContent {
        /// Actual event owning the requested field.
        reference: EventRef,
        /// Exact field within the event's authorized content scope.
        field: ContentField,
        /// Position in the captured content.
        index: u32,
        /// The complete authorized chunk, within the supplied byte budget.
        text: String,
    },
    /// An explicitly requested excerpt from the exact captured version.
    MemoryText {
        /// Version that supplied the excerpt.
        reference: MemoryRef,
        /// UTF-8 excerpt within the supplied byte budget, if retained.
        text: Option<String>,
        /// The byte budget limited the displayed text.
        truncated: bool,
    },
    /// An ordered comparison of two exact versions at an explicit cut.
    MemoryDiff {
        /// Shared comparison result, also returned by the HTTP operation.
        #[serde(flatten)]
        comparison: VersionDiff,
    },
}

/// One actual invocation and the resolved origins of its submitted fragments.
#[derive(Serialize)]
pub struct ContextEvidence {
    /// Recorded model context event.
    pub reference: EventRef,
    /// Actual invocation identified by the Execution Hook.
    pub invocation_id: String,
    /// Original recall slots by fragment, retaining unresolved positions.
    pub origins: Vec<Vec<Option<VerifiedRecall>>>,
    /// Extent of the source mapping captured at the client.
    pub mapping_coverage: MappingCoverage,
    /// Whether the invocation has a bounded inline request at chunk zero.
    pub request_inline: bool,
    /// Whether the invocation has a bounded inline response at chunk zero.
    pub response_inline: bool,
    /// Recorded model request fields carried as separate content.
    pub contents: Vec<ContentSummary>,
}

/// Outcome confirmed by a recorded task result.
#[derive(Serialize)]
pub struct TerminalEvidence {
    /// Actual result event.
    pub reference: EventRef,
    /// Recorded terminal outcome.
    pub outcome: TaskOutcome,
    /// Recorded result fields carried as separate content.
    pub contents: Vec<ContentSummary>,
}

/// Bounded matching references from the same literal search used by Workbench.
#[derive(Serialize)]
pub struct EvidenceMatches {
    /// Matching records in Journal receipt order without their bodies.
    pub versions: Vec<EvidenceMatch>,
    /// More matches exist beyond the result limit.
    pub truncated: bool,
}

/// Exact identities of a text match and its original capture.
#[derive(Serialize)]
pub struct EvidenceMatch {
    /// Scoped immutable version.
    pub reference: MemoryRef,
    /// Original capture event.
    pub captured_by: EventRef,
}

impl Journal {
    /// Resolve one local evidence reference under the current read grant.
    ///
    /// Metadata is the default. Explicit content sections are bounded and use
    /// the same immutable version or owned event slot as the normal queries.
    ///
    /// # Errors
    /// Rejects unauthorized reads, inexact references, and invalid sections.
    /// Reports a content budget that cannot accommodate the requested chunk.
    pub async fn inspect_evidence(
        &self,
        token: &str,
        query: InspectEvidence,
    ) -> Result<EvidenceDetail, Error> {
        self.authorize_read(token)?;
        match (query.reference, query.section) {
            (InspectRef::Event { reference }, None) => {
                let event = self
                    .event(token, &reference.source_id, &reference.event_id)
                    .await?;
                let mut contents = event.contents;
                contents.extend(inline_extraction_summaries(&event.observation.payload));
                let related_extraction = event
                    .operation_event_id
                    .map(|id| event_ref(event.source_id, id));
                Ok(EvidenceDetail::Event {
                    reference,
                    event_kind: observation_kind(&event.observation.payload),
                    position: event.position,
                    received_at: event.received_at,
                    run_id: event.observation.run_id,
                    related_extraction,
                    contents,
                })
            }
            (InspectRef::Memory { reference }, None) => {
                let version = self.exact_version(token, &reference).await?;
                let previous = version.previous_version_id.map(|version_id| MemoryRef {
                    key: reference.key.clone(),
                    version_id,
                });
                Ok(EvidenceDetail::Memory {
                    reference,
                    captured_by: event_ref(version.source_id, version.captured_by),
                    native_times: version.native_times,
                    previous,
                    byte_length: version.text.as_ref().map(|text| text.len().to_string()),
                })
            }
            (InspectRef::Check { check_id }, None) => Ok(EvidenceDetail::Check {
                result: self.check_result(token, &check_id).await?,
            }),
            (InspectRef::Run { run_id, through }, None) => Ok(run_detail(
                self.run_at(token, &self.sources.execution.id, &run_id, through)
                    .await?,
            )),
            (
                InspectRef::Event { reference },
                Some(InspectSection::EventContent {
                    field,
                    index,
                    maximum_bytes,
                }),
            ) => {
                let budget = content_budget(maximum_bytes)?;
                let chunk = self
                    .content_chunk(
                        token,
                        &reference.source_id,
                        &reference.event_id,
                        field,
                        index,
                    )
                    .await?;
                if chunk.text.len() > budget {
                    return Err(Error::ContentBudgetExceeded);
                }
                Ok(EvidenceDetail::EventContent {
                    reference,
                    field,
                    index,
                    text: chunk.text,
                })
            }
            (
                InspectRef::Memory { reference },
                Some(InspectSection::MemoryLineage {
                    through,
                    maximum_hops,
                }),
            ) => {
                let lineage = self
                    .version_lineage(
                        token,
                        &reference.version_id,
                        Some(&reference.key),
                        through,
                        maximum_hops,
                    )
                    .await?;
                Ok(EvidenceDetail::MemoryLineage { reference, lineage })
            }
            (
                InspectRef::Memory { reference },
                Some(InspectSection::MemoryText { maximum_bytes }),
            ) => {
                let budget = content_budget(maximum_bytes)?;
                let version = self.exact_version(token, &reference).await?;
                let truncated = version
                    .text
                    .as_ref()
                    .is_some_and(|text| text.len() > budget);
                let text = version.text.map(|mut value| {
                    value.truncate(value.floor_char_boundary(budget));
                    value
                });
                Ok(EvidenceDetail::MemoryText {
                    reference,
                    text,
                    truncated,
                })
            }
            (
                InspectRef::Memory { reference },
                Some(InspectSection::MemoryDiff {
                    against,
                    through,
                    maximum_bytes,
                }),
            ) => Ok(EvidenceDetail::MemoryDiff {
                comparison: self
                    .diff_versions(
                        token,
                        MemoryDiffRequest {
                            reference,
                            against,
                            through,
                            maximum_bytes,
                        },
                    )
                    .await?,
            }),
            _ => Err(Error::InvalidEvidenceRequest),
        }
    }

    /// Search scoped observed versions and return exact references without bodies.
    ///
    /// # Errors
    /// Returns the same authorization, invalid query and deadline errors as
    /// the Journal's literal search.
    pub async fn search_evidence(
        &self,
        token: &str,
        query: &str,
    ) -> Result<EvidenceMatches, Error> {
        let matches = self.search_versions(token, query).await?;
        Ok(EvidenceMatches {
            versions: matches
                .versions
                .into_iter()
                .map(|hit| EvidenceMatch {
                    captured_by: event_ref(hit.source_id.clone(), hit.captured_by),
                    reference: MemoryRef {
                        key: MemoryKey {
                            source_id: hit.source_id,
                            native_key: NativeKey::Id { id: hit.native_id },
                            generation: None,
                        },
                        version_id: hit.version_id,
                    },
                })
                .collect(),
            truncated: matches.truncated,
        })
    }

    /// Resolve only a key shape and lifecycle backed by the local storage.
    async fn exact_version(
        &self,
        token: &str,
        reference: &MemoryRef,
    ) -> Result<ObservedVersion, Error> {
        let id = self.exact_native_id(&reference.key)?;
        let version = self.version(token, &reference.version_id).await?;
        if version.native_id != id {
            return Err(Error::NotFound);
        }
        Ok(version)
    }

    /// Validate the native key shape the local Journal can resolve.
    pub(crate) fn exact_native_id<'a>(&self, key: &'a MemoryKey) -> Result<&'a str, Error> {
        let NativeKey::Id { id } = &key.native_key else {
            return Err(Error::NotFound);
        };
        if key.source_id != self.sources.backend.id || key.generation.is_some() {
            return Err(Error::NotFound);
        }
        Ok(id)
    }
}

fn event_ref(source_id: String, event_id: String) -> EventRef {
    EventRef {
        source_id,
        event_id,
    }
}

fn observation_kind(event: &ObservationEvent) -> &'static str {
    match event {
        ObservationEvent::Operation { .. } => "operation",
        ObservationEvent::Mutation { .. } => "mutation",
        ObservationEvent::StateObserved { .. } => "state_observed",
        ObservationEvent::Retrieval { .. } => "retrieval",
        ObservationEvent::TaskStarted { .. } => "task_started",
        ObservationEvent::ContextUse { .. } => "context_use",
        ObservationEvent::TaskResult { .. } => "task_result",
    }
}

fn run_detail(run: RunEvidence) -> EvidenceDetail {
    let event = |event_id| event_ref(run.source_id.clone(), event_id);
    let (start, business_time) = run.start.map_or((None, None), |start| {
        (Some(event(start.event_id)), start.business_time)
    });
    EvidenceDetail::Run {
        run_id: run.run_id,
        start,
        business_time: business_time.map(Box::new),
        contexts: run
            .contexts
            .into_iter()
            .map(|context| ContextEvidence {
                reference: event(context.event_id),
                invocation_id: context.invocation_id,
                origins: context
                    .memories
                    .into_iter()
                    .map(|memory| memory.sources)
                    .collect(),
                mapping_coverage: context.mapping_coverage,
                request_inline: context.request.text().is_some(),
                response_inline: context.response.text().is_some(),
                contents: context.contents,
            })
            .collect(),
        contexts_truncated: run.contexts_truncated,
        tools: run
            .tools
            .into_iter()
            .map(|tool| event(tool.event_id))
            .collect(),
        tools_truncated: run.tools_truncated,
        result: run.result.map(|result| TerminalEvidence {
            reference: event(result.event_id),
            outcome: result.outcome,
            contents: result.contents,
        }),
        recalls: run
            .recalls
            .searches
            .into_iter()
            .map(|recall| event_ref(recall.source_id, recall.event_id))
            .collect(),
        recalls_truncated: run.recalls.truncated,
        coverage: run.coverage,
    }
}
