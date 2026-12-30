//! Non-overlapping UTF-8 windows and session-local references.
//!
//! Keep location and digests in the ledger. A retry must resolve the actual
//! authorized field again, even if we already sent the corresponding text.

use std::ops::Range;

use memscope_protocol::investigation::InvestigationEvidence;
use memscope_protocol::investigation::evidence::{
    Citation, Direction, LinkedEvidenceKind, Origin, Passage,
};
use memscope_protocol::observation::BusinessTime;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::Error;

/// One authorized field. The verified quote, when present, anchors its first read.
pub(super) struct Document {
    pub(super) origin: Origin,
    pub(super) text: String,
    pub(super) anchor: Option<String>,
    pub(super) source_time: Option<Box<BusinessTime>>,
}

impl Document {
    /// Show the entire verified quote when possible, preferring nearby context
    /// on both sides. At the end, move back to use the available space.
    fn first(&self, budget: usize) -> Range<usize> {
        let text = &self.text;
        let start = self
            .anchor
            .as_deref()
            .and_then(|quote| text.find(quote).map(|offset| (offset, quote.len())))
            .map_or(0, |(offset, len)| {
                offset.saturating_sub(budget.saturating_sub(len) / 2)
            });
        let start = text.ceil_char_boundary(start.min(text.len().saturating_sub(budget)));
        start..text.floor_char_boundary(start.saturating_add(budget).min(text.len()))
    }

    /// The Workbench and MCP calculate the same initial window.
    pub(super) fn fill_preview(&self, preview: &mut InvestigationEvidence, budget: usize) {
        let Origin::Recording { event, .. } = &self.origin else {
            return;
        };
        let span = self.first(budget);
        preview.event = Some(event.clone());
        preview.truncated = span.len() < self.text.len();
        preview.text = Some(self.text[span].into());
    }

    /// Identify a complete field without retaining a second content copy.
    pub(super) fn fingerprint(&self) -> [u8; 32] {
        Sha256::digest(self.text.as_bytes()).into()
    }
}

/// A resolved passage and the complete text against which its range was verified.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(super) struct Seen {
    pub(super) location: Citation,
    pub(super) fingerprint: [u8; 32],
    pub(super) length: usize,
    text_digest: [u8; 32],
}

/// Receipts are append-only. A one-based citation identifies one occurrence
/// even when two fields have exactly the same text.
#[derive(Default)]
pub(super) struct ReadHistory {
    pub(super) seen: Vec<Seen>,
}

impl ReadHistory {
    /// Resolve a handle issued on this connection. A bare event ID is never accepted.
    pub(super) fn cited(&self, handle: u8) -> Result<&Seen, Error> {
        handle
            .checked_sub(1)
            .and_then(|index| self.seen.get(usize::from(index)))
            .ok_or(Error::InvalidEvidenceRequest)
    }

    /// Return the next non-overlapping passage, an explicit gap, or previous
    /// handles. Only new bytes can produce new citations.
    pub(super) fn read(
        &mut self,
        document: Option<Document>,
        direction: Option<Direction>,
        budget: usize,
    ) -> Result<Passage, Error> {
        let Some(doc) = document else {
            return Ok(Passage::Unavailable);
        };
        if doc.text.is_empty() {
            return Ok(Passage::Unavailable);
        }
        let fingerprint = doc.fingerprint();
        let mut prior = Vec::new();
        for (index, seen) in self.seen.iter().enumerate() {
            if seen.location.origin == doc.origin {
                if seen.fingerprint != fingerprint {
                    return Err(Error::Conflict);
                }
                prior.push((handle(index)?, &seen.location));
            }
        }
        prior.sort_unstable_by_key(|(_, location)| location.start);
        let text = &doc.text;
        let (range, earlier, later) = match (prior.first(), prior.last(), direction) {
            (None, None, None) => {
                let range = doc.first(budget);
                let earlier = range.start > 0;
                let later = range.end < text.len();
                (range, earlier, later)
            }
            (None, _, _) => return Err(Error::InvalidEvidenceRequest),
            (Some((_, first)), Some((_, last)), Some(Direction::Earlier)) if first.start > 0 => {
                let start = text.ceil_char_boundary(first.start.saturating_sub(budget));
                (start..first.start, start > 0, last.end < text.len())
            }
            (Some((_, first)), Some((_, last)), Some(Direction::Later))
                if last.end < text.len() =>
            {
                let end = text.floor_char_boundary(last.end.saturating_add(budget).min(text.len()));
                (last.end..end, first.start > 0, end < text.len())
            }
            _ => {
                return Ok(Passage::AlreadyRead {
                    citations: prior.into_iter().map(|(handle, _)| handle).collect(),
                });
            }
        };
        if range.is_empty() {
            return Err(Error::ContentBudgetExceeded);
        }
        let source_time = prior.is_empty().then_some(doc.source_time).flatten();
        let location = Citation {
            origin: doc.origin,
            start: range.start,
            end: range.end,
        };
        let slice = &text[range];
        let text_digest: [u8; 32] = Sha256::digest(slice.as_bytes()).into();
        let same_text_as = self
            .seen
            .iter()
            .position(|entry| entry.text_digest == text_digest)
            .map(handle)
            .transpose()?;
        let citation = handle(self.seen.len())?;
        let recall_position = match &location.origin {
            Origin::Recording {
                field: LinkedEvidenceKind::RecallSlot,
                slot: Some(slot),
                ..
            } => slot.checked_add(1),
            _ => None,
        };
        self.seen.push(Seen {
            location,
            fingerprint,
            length: text.len(),
            text_digest,
        });
        Ok(Passage::Read {
            citation,
            earlier,
            later,
            same_text_as,
            recall_position,
            source_time,
            text: same_text_as.is_none().then(|| slice.to_owned()),
        })
    }
}

/// Public citation numbers start at one and are bounded by the read allowance.
fn handle(index: usize) -> Result<u8, Error> {
    u8::try_from(index + 1).map_err(|_| Error::ContentBudgetExceeded)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Use mixed-width characters to catch off-by-one errors at both edges.
    fn document() -> Document {
        Document {
            origin: Origin::Review,
            text: "前一段。considering出行。下一段".into(),
            anchor: Some("considering".into()),
            source_time: None,
        }
    }

    #[test]
    fn adjacent_reads_reconstruct_the_source_once_and_keep_the_anchor() {
        let mut history = ReadHistory::default();
        let first = history.read(Some(document()), None, 14).unwrap();
        assert!(matches!(
            first,
            Passage::Read { text: Some(ref text), earlier: true, later: true, .. }
                if text.contains("considering")
        ));
        for direction in [Direction::Earlier, Direction::Later] {
            loop {
                match history.read(Some(document()), Some(direction), 6).unwrap() {
                    Passage::Read {
                        text: Some(text), ..
                    } => assert!(text.len() <= 6),
                    Passage::AlreadyRead { .. } => break,
                    _ => panic!("expected an adjacent window"),
                }
            }
        }
        let Passage::AlreadyRead { citations } = history.read(Some(document()), None, 14).unwrap()
        else {
            panic!("duplicate payload")
        };
        let mut end = 0;
        for id in citations {
            let item = &history.cited(id).unwrap().location;
            assert_eq!(item.start, end);
            end = item.end;
        }
        assert_eq!(end, document().text.len());
    }
}
