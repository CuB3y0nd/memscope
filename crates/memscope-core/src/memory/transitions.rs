//! Validation of native evidence for direct version transitions.

use crate::evidence::{MAX_CAPTURED_CONTENT_BYTES, valid_event_id};
use memscope_protocol::observation::NativeWrite;

/// Validate a native position, optional user scope and exact predecessor claim.
pub(crate) fn valid_write(
    evidence: &NativeWrite,
    event_id: &str,
    operation_id: Option<&str>,
) -> bool {
    let Some(position) = native_position(&evidence.position) else {
        return false;
    };
    operation_id.is_some()
        && evidence
            .user_scope
            .as_deref()
            .is_none_or(|scope| (1..=128).contains(&scope.len()) && !scope.contains('\0'))
        && evidence.previous.as_ref().is_none_or(|previous| {
            evidence.update != Some(false)
                && previous.event_id != event_id
                && valid_event_id(&previous.event_id)
                && native_position(&previous.position).is_some_and(|earlier| earlier < position)
                && (1..=MAX_CAPTURED_CONTENT_BYTES).contains(&previous.text.len())
                && !previous.text.contains('\0')
        })
}

/// Accept only canonical unsigned receipt numbers without lossy conversion.
pub(crate) fn native_position(value: &str) -> Option<u64> {
    let position = value.parse::<u64>().ok()?;
    (position.to_string() == value).then_some(position)
}
