//! Identity, payload and size checks for live observation ingest.

use memscope_protocol::observation::Observation;
use memscope_protocol::observation::{
    CapturedText, MutationKind, ObservationEvent, OperationStatus,
};
use memscope_protocol::observation::{OperationInputs, OperationName};

use crate::evidence::business_time::{valid_declaration, valid_pointer};
use crate::evidence::{MAX_CAPTURED_CONTENT_BYTES, valid_event_id};
use crate::journal::coverage;
use crate::journal::sources::valid_source_id;
use crate::memory::transitions;

/// Maximum UTF-8 byte length for an individual captured text fragment.
const MAX_TEXT_FRAGMENT_BYTES: usize = 4096;

/// Check the storage bounds of a captured fragment, if text was available.
fn valid_fragment(content: &CapturedText) -> bool {
    content
        .text()
        .is_none_or(|value| value.len() <= MAX_TEXT_FRAGMENT_BYTES && !value.contains('\0'))
}

/// Check the identity, payload bounds, and field combinations for live ingest.
pub(super) fn valid(event: &Observation) -> bool {
    let text = |value: &str, max| !value.is_empty() && value.len() <= max && !value.contains('\0');
    valid_event_id(&event.event_id)
        && event
            .producer_id
            .as_deref()
            .is_some_and(coverage::valid_stream_id)
        && event
            .producer_epoch
            .as_deref()
            .is_some_and(coverage::valid_stream_id)
        && event
            .session_id
            .as_ref()
            .is_none_or(|session| text(session, 128))
        && event.run_id.as_deref().is_none_or(valid_event_id)
        && matches!(
            event.payload,
            ObservationEvent::Operation { .. }
                | ObservationEvent::Mutation { .. }
                | ObservationEvent::Retrieval { .. }
        ) == event.operation_id.is_some()
        && event
            .operation_id
            .as_deref()
            .is_none_or(|operation| valid_event_id(operation) && operation != event.event_id)
        && event.authentication.as_ref().is_none_or(|evidence| {
            let subject = &evidence.principal.subject;
            (1..=128).contains(&subject.len()) && !subject.chars().any(char::is_control)
        })
        && event.request_context.as_ref().is_none_or(|context| {
            let time = &context.business_time;
            matches!(event.payload, ObservationEvent::TaskStarted { .. })
                && valid_declaration(time)
                && valid_source_id(&time.basis.source_id)
                && valid_event_id(&time.basis.event_id)
        })
        && match &event.payload {
            ObservationEvent::Operation {
                name,
                status,
                inputs,
                output,
            } => {
                (matches!(status, OperationStatus::Returned) || output.text().is_none())
                    && valid_fragment(output)
                    && match (name, inputs) {
                        (OperationName::Memory, OperationInputs::Memory { .. }) => {
                            matches!(status, OperationStatus::Failed | OperationStatus::Cancelled)
                                && matches!(output, CapturedText::NotCaptured)
                        }
                        (OperationName::Extract, OperationInputs::Extraction(inputs)) => {
                            event.session_id.is_some()
                                && [
                                    &inputs.new_messages,
                                    &inputs.recent_messages,
                                    &inputs.existing_memories,
                                ]
                                .into_iter()
                                .all(valid_fragment)
                                && inputs.request.as_ref().is_none_or(valid_fragment)
                                && inputs.recent_message_sources.len() <= 10
                                && inputs
                                    .recent_message_sources
                                    .windows(2)
                                    .all(|pair| pair[0].start < pair[1].start)
                                && inputs.recent_message_sources.iter().all(|origin| {
                                    origin.start <= MAX_CAPTURED_CONTENT_BYTES
                                        && valid_event_id(&origin.event_id)
                                        && valid_source_id(&origin.source_id)
                                        && valid_pointer(&origin.input_at)
                                })
                        }
                        (
                            OperationName::Tool,
                            OperationInputs::Tool {
                                tool_name,
                                arguments,
                            },
                        ) => {
                            event.run_id.is_some()
                                && text(tool_name, 128)
                                && valid_fragment(arguments)
                        }
                        _ => false,
                    }
            }
            ObservationEvent::Mutation {
                native_id,
                change,
                text: body,
                native_times,
                native_write,
                extraction_event_id,
            } => match change {
                MutationKind::Delete => {
                    text(native_id, 128)
                        && body.is_none()
                        && native_times.is_none()
                        && native_write.is_none()
                        && extraction_event_id.is_none()
                }
                MutationKind::Write => {
                    text(native_id, 128)
                        && body
                            .as_deref()
                            .is_some_and(|body| text(body, MAX_CAPTURED_CONTENT_BYTES))
                        && extraction_event_id.as_deref().is_none_or(|origin| {
                            valid_event_id(origin)
                                && origin != event.event_id
                                && event.session_id.is_some()
                        })
                        && native_write.as_ref().is_none_or(|evidence| {
                            transitions::valid_write(
                                evidence,
                                &event.event_id,
                                event.operation_id.as_deref(),
                            )
                        })
                        && native_times.as_ref().is_none_or(|times| {
                            (times.created_at.is_some() || times.updated_at.is_some())
                                && [times.created_at.as_deref(), times.updated_at.as_deref()]
                                    .into_iter()
                                    .flatten()
                                    .all(|value| {
                                        value.len() <= 35
                                            && value.parse::<jiff::Timestamp>().is_ok()
                                    })
                        })
                }
            },
            ObservationEvent::Retrieval { query, hits } => {
                text(query, 4096)
                    && hits.len() <= 20
                    && hits.iter().all(|hit| {
                        text(&hit.native_id, 128)
                            && text(&hit.text, MAX_CAPTURED_CONTENT_BYTES)
                            && hit.native_revision.as_ref().is_none_or(|revision| {
                                transitions::native_position(&revision.position).is_some()
                            })
                    })
            }
            ObservationEvent::StateObserved { .. } => false,
            ObservationEvent::TaskStarted { input } => {
                event.run_id.is_some() && valid_fragment(input)
            }
            ObservationEvent::ContextUse {
                invocation_id,
                model,
                request,
                response,
                memories,
                ..
            } => {
                event.run_id.is_some()
                    && valid_event_id(invocation_id)
                    && model.as_deref().is_none_or(|value| text(value, 128))
                    && valid_fragment(request)
                    && valid_fragment(response)
                    && memories.len() <= 20
                    && memories.iter().all(|memory| {
                        memory.injected.text().is_some()
                            && valid_fragment(&memory.injected)
                            && memory.sources.len() <= 20
                            && memory.sources.iter().all(|reference| {
                                valid_source_id(&reference.source_id)
                                    && valid_event_id(&reference.event_id)
                                    && reference.position < 20
                                    && text(&reference.native_id, 128)
                            })
                    })
            }
            ObservationEvent::TaskResult { output, .. } => {
                event.run_id.is_some()
                    && output.as_ref().is_none_or(|value| {
                        serde_json::to_vec(value)
                            .is_ok_and(|bytes| bytes.len() <= MAX_CAPTURED_CONTENT_BYTES)
                    })
            }
        }
}
