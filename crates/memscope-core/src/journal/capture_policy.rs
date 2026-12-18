//! Admit only the execution fields approved by the deployment.

use memscope_protocol::evidence::{ContentField, ContentRecord};
use memscope_protocol::observation::EventBatch;
use memscope_protocol::observation::{ObservationEvent, OperationInputs};
use memscope_protocol::sdk::ExecutionCapture;

/// Enforce the approved execution fields on both inline and chunked evidence.
pub(super) fn allows_execution(capture: ExecutionCapture, batch: &EventBatch) -> bool {
    batch.events.iter().all(|event| match &event.payload {
        ObservationEvent::TaskStarted { input } => {
            capture.input || (input.text().is_none() && event.request_context.is_none())
        }
        ObservationEvent::TaskResult { output, .. } => capture.output || output.is_none(),
        ObservationEvent::ContextUse {
            request,
            response,
            memories,
            ..
        } => {
            capture.request
                || (request.text().is_none() && response.text().is_none() && memories.is_empty())
        }
        ObservationEvent::Operation {
            inputs: OperationInputs::Tool { arguments, .. },
            output,
            ..
        } => {
            (capture.input || arguments.text().is_none())
                && (capture.output || output.text().is_none())
        }
        _ => true,
    }) && batch.contents.iter().all(|content| {
        let field = match content {
            ContentRecord::Manifest(manifest) => manifest.field,
            ContentRecord::Chunk(chunk) => chunk.field,
        };
        match field {
            ContentField::TaskOutput | ContentField::ToolOutput => capture.output,
            ContentField::ModelRequest | ContentField::ModelResponse => capture.request,
            _ => false,
        }
    })
}
