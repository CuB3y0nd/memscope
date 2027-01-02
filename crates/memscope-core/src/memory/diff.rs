//! Bounded comparisons of exact observed versions at one Journal boundary.

use memscope_protocol::evidence::{EventRef, MemoryRef};
use memscope_protocol::inspection::{
    AttributeDiff, BodyStatus, ComparedBody, ComparedVersion, MemoryDiffRequest, NativeTimesDiff,
    TextDiff, TextDiffSegment, TextDiffStatus, VersionDiff,
};
use sqlx::PgConnection;

use super::ObservedVersion;
use crate::evidence::content_budget;
use crate::{Error, Journal};

impl Journal {
    /// Compare two exact MemoryRefs under one authorized, explicit Journal cut.
    ///
    /// Both observations and the current boundary are read in one repeatable-read
    /// snapshot. Body availability reflects that snapshot; later content delivery
    /// can make a fresh read more complete without changing either reference.
    /// This query reads only Journal storage and never invokes the Target.
    ///
    /// # Errors
    /// Rejects unauthorized, inexact, missing or future-bounded reads, invalid
    /// content budgets, and storage failures without exposing the other side.
    pub async fn diff_versions(
        &self,
        token: &str,
        request: MemoryDiffRequest,
    ) -> Result<VersionDiff, Error> {
        self.authorize_read(token)?;
        let budget = content_budget(request.maximum_bytes)?;
        let before_id = self.exact_native_id(&request.reference.key)?.to_owned();
        let after_id = self.exact_native_id(&request.against.key)?.to_owned();
        let through = request.through.get();
        let mut snapshot = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *snapshot)
            .await?;
        let current = sqlx::query_scalar::<_, i64>("SELECT position FROM journal_cursor")
            .fetch_one(&mut *snapshot)
            .await?;
        if through > current {
            return Err(Error::InvalidEvidenceRequest);
        }
        let source = &self.sources.backend.id;
        let before = read_side(
            &mut snapshot,
            source,
            &request.reference.version_id,
            &before_id,
            through,
        )
        .await?;
        let after = read_side(
            &mut snapshot,
            source,
            &request.against.version_id,
            &after_id,
            through,
        )
        .await?;

        let ObservedVersion {
            text: before_text,
            native_times: before_times,
            captured_by: before_capture,
            ..
        } = before;
        let ObservedVersion {
            text: after_text,
            native_times: after_times,
            captured_by: after_capture,
            ..
        } = after;
        let before_length = before_text.as_ref().map(|text| text.len());
        let after_length = after_text.as_ref().map(|text| text.len());
        let (text, before_truncated, after_truncated) =
            compare_text(before_text.as_deref(), after_text.as_deref(), budget);
        let native_times = NativeTimesDiff {
            created_at: attribute_diff(
                before_times
                    .as_ref()
                    .and_then(|times| times.created_at.as_deref()),
                after_times
                    .as_ref()
                    .and_then(|times| times.created_at.as_deref()),
            ),
            updated_at: attribute_diff(
                before_times
                    .as_ref()
                    .and_then(|times| times.updated_at.as_deref()),
                after_times
                    .as_ref()
                    .and_then(|times| times.updated_at.as_deref()),
            ),
        };
        Ok(VersionDiff {
            before: compared_side(
                request.reference,
                source.clone(),
                before_capture,
                before_length,
                before_truncated,
            ),
            after: compared_side(
                request.against,
                source.clone(),
                after_capture,
                after_length,
                after_truncated,
            ),
            through: through.to_string(),
            text,
            native_times,
        })
    }
}

async fn read_side(
    snapshot: &mut PgConnection,
    source: &str,
    version_id: &str,
    native_id: &str,
    through: i64,
) -> Result<ObservedVersion, Error> {
    sqlx::query_as(
        "SELECT v.source_id, v.version_id, v.native_id, v.body AS text,
                e.event_id AS captured_by,
                e.observation #> '{payload,native_times}' AS native_times,
                transition.previous_version_id
         FROM memory_version_content v
         JOIN journal_events e ON e.position = v.position AND e.source_id = v.source_id
         LEFT JOIN verified_version_transitions transition
                ON transition.source_id = v.source_id AND transition.position = v.position
         WHERE v.source_id = $1 AND v.version_id = $2 AND v.native_id = $3
           AND v.position <= $4",
    )
    .bind(source)
    .bind(version_id)
    .bind(native_id)
    .bind(through)
    .fetch_optional(snapshot)
    .await?
    .ok_or(Error::NotFound)
}

fn compared_side(
    reference: MemoryRef,
    source_id: String,
    event_id: String,
    byte_length: Option<usize>,
    truncated: bool,
) -> ComparedVersion {
    let status = match (byte_length, truncated) {
        (None, _) => BodyStatus::Unavailable,
        (Some(_), true) => BodyStatus::Partial,
        (Some(_), false) => BodyStatus::Complete,
    };
    ComparedVersion {
        reference,
        captured_by: EventRef {
            source_id,
            event_id,
        },
        body: ComparedBody {
            status,
            byte_length: byte_length.map(|length| length.to_string()),
        },
    }
}

fn attribute_diff(before: Option<&str>, after: Option<&str>) -> AttributeDiff {
    AttributeDiff {
        before: before.map(str::to_owned),
        after: after.map(str::to_owned),
        changed: before.zip(after).map(|(before, after)| before != after),
    }
}

fn compare_text(
    before: Option<&str>,
    after: Option<&str>,
    budget: usize,
) -> (TextDiff, bool, bool) {
    let (Some(before), Some(after)) = (before, after) else {
        return (
            TextDiff {
                changed: None,
                segments: Vec::new(),
            },
            false,
            false,
        );
    };
    let segments = diff_lines(before, after);
    let (segments, before_emitted, after_emitted) = bound_segments(segments, budget);
    (
        TextDiff {
            changed: Some(before != after),
            segments,
        },
        before_emitted < before.len(),
        after_emitted < after.len(),
    )
}

fn diff_lines(before: &str, after: &str) -> Vec<TextDiffSegment> {
    let mut segments = Vec::new();
    if before == after {
        push_segment(&mut segments, TextDiffStatus::Unchanged, before);
    } else {
        let before_lines = before.split_inclusive('\n').collect::<Vec<_>>();
        let after_lines = after.split_inclusive('\n').collect::<Vec<_>>();
        let prefix = before_lines
            .iter()
            .zip(&after_lines)
            .take_while(|(left, right)| left == right)
            .count();
        let suffix = before_lines[prefix..]
            .iter()
            .rev()
            .zip(after_lines[prefix..].iter().rev())
            .take_while(|(left, right)| left == right)
            .count();
        push_lines(
            &mut segments,
            TextDiffStatus::Unchanged,
            &before_lines[..prefix],
        );
        compare_middle(
            &mut segments,
            &before_lines[prefix..before_lines.len() - suffix],
            &after_lines[prefix..after_lines.len() - suffix],
        );
        push_lines(
            &mut segments,
            TextDiffStatus::Unchanged,
            &before_lines[before_lines.len() - suffix..],
        );
    }
    segments
}

fn compare_middle(segments: &mut Vec<TextDiffSegment>, before: &[&str], after: &[&str]) {
    const MAX_MATRIX_CELLS: usize = 512 * 512;
    if before.len().saturating_mul(after.len()) > MAX_MATRIX_CELLS {
        push_lines(segments, TextDiffStatus::Removed, before);
        push_lines(segments, TextDiffStatus::Added, after);
        return;
    }

    let columns = after.len() + 1;
    let mut lengths = vec![0_u32; (before.len() + 1) * columns];
    for left in (0..before.len()).rev() {
        for right in (0..after.len()).rev() {
            lengths[left * columns + right] = if before[left] == after[right] {
                lengths[(left + 1) * columns + right + 1] + 1
            } else {
                lengths[(left + 1) * columns + right].max(lengths[left * columns + right + 1])
            };
        }
    }

    let (mut left, mut right) = (0, 0);
    while left < before.len() && right < after.len() {
        if before[left] == after[right] {
            push_segment(segments, TextDiffStatus::Unchanged, before[left]);
            left += 1;
            right += 1;
        } else if lengths[(left + 1) * columns + right] >= lengths[left * columns + right + 1] {
            push_segment(segments, TextDiffStatus::Removed, before[left]);
            left += 1;
        } else {
            push_segment(segments, TextDiffStatus::Added, after[right]);
            right += 1;
        }
    }
    push_lines(segments, TextDiffStatus::Removed, &before[left..]);
    push_lines(segments, TextDiffStatus::Added, &after[right..]);
}

fn bound_segments(
    segments: Vec<TextDiffSegment>,
    budget: usize,
) -> (Vec<TextDiffSegment>, usize, usize) {
    let mut bounded = Vec::new();
    let (mut before_emitted, mut after_emitted) = (0, 0);
    for segment in segments {
        let length = segment.text.len();
        let before_required = usize::from(segment.status != TextDiffStatus::Added) * length;
        let after_required = usize::from(segment.status != TextDiffStatus::Removed) * length;
        let before_remaining = budget.saturating_sub(before_emitted);
        let after_remaining = budget.saturating_sub(after_emitted);
        if before_required > before_remaining || after_required > after_remaining {
            let allowed = match segment.status {
                TextDiffStatus::Unchanged => before_remaining.min(after_remaining),
                TextDiffStatus::Removed => before_remaining,
                TextDiffStatus::Added => after_remaining,
            };
            let allowed = segment.text.floor_char_boundary(allowed);
            if allowed > 0 {
                push_segment(&mut bounded, segment.status, &segment.text[..allowed]);
                before_emitted += usize::from(segment.status != TextDiffStatus::Added) * allowed;
                after_emitted += usize::from(segment.status != TextDiffStatus::Removed) * allowed;
            }
            break;
        }
        before_emitted += before_required;
        after_emitted += after_required;
        push_segment(&mut bounded, segment.status, &segment.text);
    }
    (bounded, before_emitted, after_emitted)
}

fn push_lines(segments: &mut Vec<TextDiffSegment>, status: TextDiffStatus, lines: &[&str]) {
    push_segment(segments, status, &lines.concat());
}

fn push_segment(segments: &mut Vec<TextDiffSegment>, status: TextDiffStatus, text: &str) {
    if text.is_empty() {
        return;
    }
    if let Some(previous) = segments.last_mut()
        && previous.status == status
    {
        previous.text.push_str(text);
        return;
    }
    segments.push(TextDiffSegment {
        status,
        text: text.to_owned(),
    });
}

#[cfg(test)]
mod tests {
    use super::{TextDiffSegment, TextDiffStatus, attribute_diff, compare_text};

    fn segment(status: TextDiffStatus, text: &str) -> TextDiffSegment {
        TextDiffSegment {
            status,
            text: text.to_owned(),
        }
    }

    #[test]
    fn preserves_multiline_changes_and_line_endings() {
        let (diff, before_truncated, after_truncated) =
            compare_text(Some("same\nold\nend\n"), Some("same\nnew\nend\n"), 8192);
        assert_eq!(diff.changed, Some(true));
        assert!(!before_truncated && !after_truncated);
        assert_eq!(
            diff.segments,
            vec![
                segment(TextDiffStatus::Unchanged, "same\n"),
                segment(TextDiffStatus::Removed, "old\n"),
                segment(TextDiffStatus::Added, "new\n"),
                segment(TextDiffStatus::Unchanged, "end\n"),
            ]
        );
    }

    #[test]
    fn distinguishes_empty_identical_and_unavailable_text() {
        let (empty, _, _) = compare_text(Some(""), Some(""), 8192);
        assert_eq!(empty.changed, Some(false));
        assert!(empty.segments.is_empty());
        let (added, _, _) = compare_text(Some(""), Some("first\n"), 8192);
        assert_eq!(
            added.segments,
            vec![segment(TextDiffStatus::Added, "first\n")]
        );
        let (unavailable, before_truncated, after_truncated) =
            compare_text(None, Some("first\n"), 8192);
        assert_eq!(unavailable.changed, None);
        assert!(unavailable.segments.is_empty());
        assert!(!before_truncated && !after_truncated);
    }

    #[test]
    fn bounds_large_comparisons_without_losing_order() {
        let before = (0..600)
            .map(|line| format!("before {line}\n"))
            .collect::<String>();
        let after = (0..600)
            .map(|line| format!("after {line}\n"))
            .collect::<String>();
        let (diff, before_truncated, after_truncated) =
            compare_text(Some(&before), Some(&after), before.len().max(after.len()));
        assert_eq!(
            diff.segments,
            vec![
                segment(TextDiffStatus::Removed, &before),
                segment(TextDiffStatus::Added, &after),
            ]
        );
        assert!(!before_truncated && !after_truncated);
    }

    #[test]
    fn bounds_both_sides_without_splitting_utf8() {
        let (diff, before_truncated, after_truncated) = compare_text(Some("證🙂"), Some("證🙂"), 5);
        assert_eq!(diff.changed, Some(false));
        assert_eq!(
            diff.segments,
            vec![segment(TextDiffStatus::Unchanged, "證")]
        );
        assert!(before_truncated && after_truncated);

        let (diff, _, _) = compare_text(Some("shared\nold\nend\n"), Some("shared\nnew\nend\n"), 5);
        assert_eq!(
            diff.segments,
            vec![segment(TextDiffStatus::Unchanged, "share")]
        );
    }

    #[test]
    fn leaves_attribute_comparison_unknown_when_a_value_is_unavailable() {
        assert_eq!(attribute_diff(None, None).changed, None);
        assert_eq!(attribute_diff(Some("same"), None).changed, None);
        assert_eq!(attribute_diff(None, Some("same")).changed, None);
        assert_eq!(
            attribute_diff(Some("same"), Some("same")).changed,
            Some(false)
        );
        assert_eq!(
            attribute_diff(Some("before"), Some("after")).changed,
            Some(true)
        );
    }
}
