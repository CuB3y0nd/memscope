//! Present verified trace relationships to clients that read MCP text.

use memscope_protocol::{MemorySourceTrace, TraceEvent, TraceStop};

/// Describe the selected fragment from its earliest known source to model input.
///
/// The order follows verified relationships. Receipt times, business dates,
/// and downstream task outcomes do not determine those relationships.
pub(super) fn relationships(trace: &MemorySourceTrace) -> String {
    let mut lines = vec![
        "Verified provenance in source-to-model direction. Journal receipt describes when evidence arrived."
            .to_owned(),
    ];
    if let (Some(extraction), Some(write)) = (&trace.extraction, &trace.write) {
        lines.push(format!(
            "Extraction {} and write {} belong to the same backend operation. [same_operation]",
            event_ref(extraction),
            event_ref(write)
        ));
    }
    if let (Some(write), Some(version)) = (&trace.write, &trace.version) {
        lines.push(format!(
            "Write {} captured historical version {}/{}. [captured_version]",
            event_ref(write),
            write.source_id,
            version.version_id
        ));
    }
    if let Some(recall) = &trace.recall {
        let observed_recall = event_ref(&recall.event);
        if let Some(version) = &trace.version {
            lines.push(format!(
                "Recall {} returned version {}/{} at zero-based position {}. [returned_version]",
                observed_recall, recall.event.source_id, version.version_id, recall.position
            ));
        }
        lines.push(format!(
            "Model request {} included the fragment from recall {} at zero-based position {}. [included_fragment]",
            event_ref(&trace.context),
            observed_recall,
            recall.position
        ));
    }
    if let Some(stop) = &trace.stop {
        lines.push(
            match stop {
                TraceStop::RecallUnverified => {
                    "Evidence gap: the model request has no verified recall position."
                }
                TraceStop::VersionUnverified => {
                    "Evidence gap: the historical version of the recall result is unverified."
                }
                TraceStop::ExtractionUnavailable => {
                    "Evidence gap: no extraction observation is linked to the write."
                }
            }
            .to_owned(),
        );
    }
    lines.push(
        "This trace ends at model input. Assessing the task outcome requires independent evidence."
            .to_owned(),
    );
    lines.join("\n")
}

/// Retain the registered source with every source-local event ID.
fn event_ref(event: &TraceEvent) -> String {
    format!("{}/{}", event.source_id, event.event_id)
}
