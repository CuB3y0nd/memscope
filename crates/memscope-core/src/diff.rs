//! Deterministic comparisons of exact observed memory versions.

use serde::Serialize;

use crate::{Error, Journal, ObservedVersion};

/// A bounded comparison of two immutable observations.
///
/// The argument order is caller-selected. The result does not establish native
/// operation order, a direct Version Transition, or the record's current state.
#[derive(Serialize)]
pub struct VersionDiff {
    /// Exact version supplied as the left side of the comparison.
    pub before: ObservedVersion,
    /// Exact version supplied as the right side of the comparison.
    pub after: ObservedVersion,
    /// Line-oriented comparison of the two retained text values.
    pub text: TextDiff,
    /// Native record timestamps, including values absent from either capture.
    pub native_times: NativeTimesDiff,
}

/// A deterministic, line-oriented difference between two captured strings.
#[derive(Debug, Eq, PartialEq, Serialize)]
pub struct TextDiff {
    /// Whether the complete retained strings differ.
    pub changed: bool,
    /// Ordered unchanged, removed, and added text segments.
    pub segments: Vec<TextDiffSegment>,
}

/// One run of text with the same comparison status.
#[derive(Debug, Eq, PartialEq, Serialize)]
pub struct TextDiffSegment {
    /// Whether this text occurs on both sides or only on one side.
    pub status: TextDiffStatus,
    /// Exact retained text, including its original line endings.
    pub text: String,
}

/// The side on which a text segment occurs.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TextDiffStatus {
    /// The text occurs at the corresponding position on both sides.
    Unchanged,
    /// The text occurs only in the before version.
    Removed,
    /// The text occurs only in the after version.
    Added,
}

/// Differences in backend-reported creation and modification timestamps.
#[derive(Serialize)]
pub struct NativeTimesDiff {
    /// Native record creation time on each side.
    pub created_at: AttributeDiff,
    /// Native record modification time on each side.
    pub updated_at: AttributeDiff,
}

/// Two captured values for one native attribute.
#[derive(Serialize)]
pub struct AttributeDiff {
    /// Value captured for the before version, or null when unavailable.
    pub before: Option<String>,
    /// Value captured for the after version, or null when unavailable.
    pub after: Option<String>,
    /// Whether the two available-or-unavailable values differ.
    pub changed: bool,
}

impl Journal {
    /// Compares two exact versions selected by the caller.
    ///
    /// Both versions must be readable under the same Journal grant. The query
    /// reads only PostgreSQL and never invokes the Target's native memory API.
    ///
    /// # Errors
    /// Rejects an unauthorized caller, returns not found if either version is
    /// unknown, and reports storage failure without exposing database details.
    pub async fn diff_versions(
        &self,
        token: &str,
        before_id: &str,
        after_id: &str,
    ) -> Result<VersionDiff, Error> {
        self.authorize_read(token)?;
        let before = self.version(token, before_id).await?;
        let after = self.version(token, after_id).await?;
        let text = compare_text(&before.text, &after.text);
        let before_times = before.native_times.as_ref();
        let after_times = after.native_times.as_ref();
        let native_times = NativeTimesDiff {
            created_at: attribute_diff(
                before_times.and_then(|times| times.created_at.as_deref()),
                after_times.and_then(|times| times.created_at.as_deref()),
            ),
            updated_at: attribute_diff(
                before_times.and_then(|times| times.updated_at.as_deref()),
                after_times.and_then(|times| times.updated_at.as_deref()),
            ),
        };
        Ok(VersionDiff {
            before,
            after,
            text,
            native_times,
        })
    }
}

fn attribute_diff(before: Option<&str>, after: Option<&str>) -> AttributeDiff {
    AttributeDiff {
        before: before.map(str::to_owned),
        after: after.map(str::to_owned),
        changed: before != after,
    }
}

fn compare_text(before: &str, after: &str) -> TextDiff {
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
    TextDiff {
        changed: before != after,
        segments,
    }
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
    use super::{TextDiffSegment, TextDiffStatus, compare_text};

    fn segment(status: TextDiffStatus, text: &str) -> TextDiffSegment {
        TextDiffSegment {
            status,
            text: text.to_owned(),
        }
    }

    #[test]
    fn preserves_multiline_changes_and_line_endings() {
        let diff = compare_text("same\nold\nend\n", "same\nnew\nend\n");
        assert!(diff.changed);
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
    fn distinguishes_empty_and_identical_text() {
        let empty = compare_text("", "");
        assert!(!empty.changed);
        assert!(empty.segments.is_empty());
        let added = compare_text("", "first\n");
        assert!(added.changed);
        assert_eq!(
            added.segments,
            vec![segment(TextDiffStatus::Added, "first\n")]
        );
        let same = compare_text("same", "same");
        assert!(!same.changed);
        assert_eq!(
            same.segments,
            vec![segment(TextDiffStatus::Unchanged, "same")]
        );
    }

    #[test]
    fn bounds_large_comparisons_without_losing_text() {
        let before = (0..600)
            .map(|line| format!("before {line}\n"))
            .collect::<String>();
        let after = (0..600)
            .map(|line| format!("after {line}\n"))
            .collect::<String>();
        let diff = compare_text(&before, &after);
        assert_eq!(
            diff.segments,
            vec![
                segment(TextDiffStatus::Removed, &before),
                segment(TextDiffStatus::Added, &after),
            ]
        );
    }
}
