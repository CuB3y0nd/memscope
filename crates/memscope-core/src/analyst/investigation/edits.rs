//! Compose literal, non-overlapping edits against one recorded body.

use std::ops::Range;

use memscope_protocol::investigation::proposal::PatchEdit;

use crate::Error;

/// Resolve every span against the same original. Each edit must touch the
/// stored evidence of every concern that it claims to address.
pub(super) fn compose(
    original: &str,
    edits: &[&PatchEdit],
    targets: &[&str],
) -> Result<String, Error> {
    if edits.is_empty() || edits.len() > 8 {
        return Err(Error::InvalidEvidenceRequest);
    }
    let concern_spans = targets
        .iter()
        .map(|target| span(original, target))
        .collect::<Result<Vec<_>, _>>()?;
    let mut spans = Vec::with_capacity(edits.len());
    for edit in edits {
        if edit.before.trim().is_empty()
            || edit.after.len() > 4096
            || edit.before == edit.after
            || edit.concerns.is_empty()
            || edit.concerns.len() > targets.len()
        {
            return Err(Error::InvalidEvidenceRequest);
        }
        let range = span(original, &edit.before)?;
        let touched = concern_spans
            .iter()
            .enumerate()
            .filter_map(|(key, concern)| {
                (range.start < concern.end && concern.start < range.end).then_some(key)
            });
        let mut declared = edit.concerns.clone();
        declared.sort_unstable();
        if !touched.eq(declared) {
            return Err(Error::InvalidEvidenceRequest);
        }
        spans.push((range, edit.after.as_str()));
    }
    spans.sort_unstable_by_key(|(range, _)| range.start);
    if spans.windows(2).any(|pair| pair[0].0.end > pair[1].0.start) {
        return Err(Error::Conflict);
    }
    let mut replacement = original.to_owned();
    for (range, after) in spans.into_iter().rev() {
        replacement.replace_range(range, after);
    }
    Ok(replacement)
}

fn span(body: &str, quote: &str) -> Result<Range<usize>, Error> {
    let start = body
        .find(quote)
        .filter(|start| !quote.is_empty() && body.rfind(quote) == Some(*start))
        .ok_or(Error::InvalidEvidenceRequest)?;
    Ok(start..start + quote.len())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn merges_changes_against_one_record_and_rejects_overlapping_claims() {
        let original = "Birch on display, Friday. Two spaces were reserved.";
        let display = PatchEdit {
            before: "on display".into(),
            after: "pickup".into(),
            concerns: vec![0],
        };
        let reservation = PatchEdit {
            before: "were reserved".into(),
            after: "were requested".into(),
            concerns: vec![1],
        };
        let targets = ["on display", "were reserved"];
        assert_eq!(
            compose(original, &[&reservation, &display], &targets).unwrap(),
            "Birch pickup, Friday. Two spaces were requested."
        );
        let overlap = PatchEdit {
            before: "Friday. Two spaces were reserved".into(),
            after: "pickup, Friday".into(),
            concerns: vec![1],
        };
        assert!(matches!(
            compose(original, &[&reservation, &overlap], &targets),
            Err(Error::Conflict)
        ));
        let undeclared = PatchEdit {
            before: original.into(),
            after: "Collection on Friday".into(),
            concerns: vec![0],
        };
        assert!(compose(original, &[&undeclared], &targets).is_err());
        assert!(compose(original, &[&display], &targets[..0]).is_err());
        assert!(compose("Birch on display or on display", &[&display], &targets[..1]).is_err());
    }
}
