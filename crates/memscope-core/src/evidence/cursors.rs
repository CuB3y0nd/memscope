//! Authenticated continuation tokens for historical Journal reads.

use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use hmac::{KeyInit, Mac, SimpleHmac};
use sha2::Sha256;

use memscope_protocol::inspection::MemoryHistoryOrder;

use crate::Error;

/// Largest page a historical read can request.
const MAX_PAGE_SIZE: u8 = 100;
const PAYLOAD_LEN: usize = 17;
const TAG_LEN: usize = 32;

/// Bounds and page size recovered from an authenticated continuation token.
pub(crate) struct Cursor {
    /// Inclusive Journal position at which the result set was frozen.
    pub through: i64,
    /// Exclusive row offset for the next page in the scope's deterministic order.
    pub before: i64,
    /// Page size fixed by the original request.
    pub limit: u8,
}

/// Query identity covered by a continuation token's signature.
#[derive(Clone, Copy)]
pub(crate) enum CursorScope<'a> {
    /// Recorded uses of one exact version.
    MemoryUses {
        /// Backend source registered with the Journal.
        source: &'a str,
        /// Immutable version selected by the query.
        version: &'a str,
    },
    /// Observed history of one native identity and restore generation.
    MemoryHistory {
        /// Backend source registered with the Journal.
        source: &'a str,
        /// Complete native identity selected by the query.
        native_id: &'a str,
        /// Native-first or Journal receipt ordering.
        order: MemoryHistoryOrder,
        /// Database restore generation selected on the first page.
        restore_generation: &'a str,
        /// Derived-view revision selected on the first page.
        projection_revision: &'a str,
    },
    /// Timeline events for the Journal.
    Timeline {
        /// Backend source registered with the Journal.
        source: &'a str,
        /// Which observations count toward the page.
        filter: super::EventFilter,
    },
}

/// Validated page size and optional continuation for a scoped query.
pub(crate) struct PageRequest {
    cursor: Option<Cursor>,
    limit: u8,
}

impl PageRequest {
    /// Validate the page size and any continuation against the query's scope.
    pub fn open(
        key: &[u8; 32],
        scope: CursorScope<'_>,
        limit: Option<u8>,
        after: Option<&str>,
    ) -> Result<Self, Error> {
        if limit.is_some_and(|value| !(1..=MAX_PAGE_SIZE).contains(&value)) {
            return Err(Error::InvalidPageSize);
        }
        let cursor = after
            .map(|token| Cursor::decode(token, key, scope))
            .transpose()?;
        let limit = match cursor.as_ref() {
            Some(cursor) if limit.is_none_or(|value| cursor.limit == value) => cursor.limit,
            Some(_) => return Err(Error::InvalidCursor),
            None => limit.unwrap_or(20),
        };
        Ok(Self { cursor, limit })
    }

    /// Return the frozen query bounds when continuing an existing result set.
    pub fn cursor(&self) -> Option<&Cursor> {
        self.cursor.as_ref()
    }

    /// Include one extra row in the fetch to detect whether another page exists.
    pub fn fetch_count(&self) -> i64 {
        i64::from(self.limit) + 1
    }

    /// Trim ordered rows to the page size and sign a continuation if more rows exist.
    pub fn finish<T>(
        &self,
        mut rows: Vec<(i64, T)>,
        through: i64,
        key: &[u8; 32],
        scope: CursorScope<'_>,
    ) -> Result<(Vec<T>, Option<String>), Error> {
        let limit = usize::from(self.limit);
        let next = if rows.len() > limit {
            rows.truncate(limit);
            rows.last()
                .map(|(position, _)| {
                    Cursor {
                        through,
                        before: *position,
                        limit: self.limit,
                    }
                    .encode(key, scope)
                })
                .transpose()?
        } else {
            None
        };
        Ok((rows.into_iter().map(|(_, item)| item).collect(), next))
    }
}

impl Cursor {
    fn encode(&self, key: &[u8; 32], scope: CursorScope<'_>) -> Result<String, Error> {
        let mut payload = Vec::with_capacity(PAYLOAD_LEN + TAG_LEN);
        payload.extend_from_slice(&self.through.to_be_bytes());
        payload.extend_from_slice(&self.before.to_be_bytes());
        payload.push(self.limit);
        let tag = signature(key, scope, &payload)?.finalize().into_bytes();
        payload.extend_from_slice(&tag);
        Ok(URL_SAFE_NO_PAD.encode(payload))
    }

    fn decode(token: &str, key: &[u8; 32], scope: CursorScope<'_>) -> Result<Self, Error> {
        if token.len() != ((PAYLOAD_LEN + TAG_LEN) * 8).div_ceil(6) {
            return Err(Error::InvalidCursor);
        }
        let bytes = URL_SAFE_NO_PAD
            .decode(token)
            .map_err(|_| Error::InvalidCursor)?;
        if bytes.len() != PAYLOAD_LEN + TAG_LEN {
            return Err(Error::InvalidCursor);
        }
        let (payload, tag) = bytes.split_at(PAYLOAD_LEN);
        signature(key, scope, payload)?
            .verify_slice(tag)
            .map_err(|_| Error::InvalidCursor)?;

        let through =
            i64::from_be_bytes(payload[..8].try_into().map_err(|_| Error::InvalidCursor)?);
        let before = i64::from_be_bytes(
            payload[8..16]
                .try_into()
                .map_err(|_| Error::InvalidCursor)?,
        );
        let limit = payload[16];
        if !(1..=through).contains(&before) || !(1..=MAX_PAGE_SIZE).contains(&limit) {
            return Err(Error::InvalidCursor);
        }
        Ok(Self {
            through,
            before,
            limit,
        })
    }
}

fn signature(
    key: &[u8; 32],
    scope: CursorScope<'_>,
    payload: &[u8],
) -> Result<SimpleHmac<Sha256>, Error> {
    let mut mac = SimpleHmac::new_from_slice(key).map_err(|_| Error::InvalidCursor)?;
    let source = match scope {
        CursorScope::MemoryUses { source, .. }
        | CursorScope::MemoryHistory { source, .. }
        | CursorScope::Timeline { source, .. } => source,
    };
    mac.update(source.as_bytes());
    mac.update(b"\0");
    match scope {
        CursorScope::MemoryUses { version, .. } => {
            mac.update(b"memory-uses\0");
            mac.update(version.as_bytes());
        }
        CursorScope::MemoryHistory {
            native_id,
            order,
            restore_generation,
            projection_revision,
            ..
        } => {
            mac.update(b"memory-history\0");
            mac.update(native_id.as_bytes());
            mac.update(b"\0");
            mac.update(match order {
                MemoryHistoryOrder::Native => b"native",
                MemoryHistoryOrder::Receipt => b"receipt",
            });
            mac.update(b"\0");
            mac.update(restore_generation.as_bytes());
            mac.update(b"\0");
            mac.update(projection_revision.as_bytes());
        }
        CursorScope::Timeline { filter, .. } => {
            mac.update(b"timeline\0");
            mac.update(&[
                u8::from(filter.include_runs),
                u8::from(filter.include_snapshots),
            ]);
        }
    }
    mac.update(b"\0");
    mac.update(payload);
    Ok(mac)
}

#[cfg(test)]
mod tests {
    use super::{Cursor, CursorScope, Error, MemoryHistoryOrder};

    #[test]
    fn continuation_preserves_bigint_boundaries_and_requires_the_original_scope() {
        let key = [43; 32];
        let cursor = Cursor {
            through: i64::MAX,
            before: (1 << 53) + 1,
            limit: 100,
        };
        let scope = CursorScope::MemoryUses {
            source: "source",
            version: "version",
        };
        let token = cursor.encode(&key, scope).expect("cursor encodes");
        let decoded = Cursor::decode(&token, &key, scope).expect("cursor decodes");
        assert_eq!(decoded.through, i64::MAX);
        assert_eq!(decoded.before, (1 << 53) + 1);
        assert_eq!(decoded.limit, 100);
        assert!(matches!(
            Cursor::decode(&token, &[42; 32], scope),
            Err(Error::InvalidCursor)
        ));
        assert!(matches!(
            Cursor::decode(
                &token,
                &key,
                CursorScope::MemoryUses {
                    source: "source",
                    version: "another"
                }
            ),
            Err(Error::InvalidCursor)
        ));
    }

    #[test]
    fn history_cursor_requires_the_key_order_and_restore_generation() {
        let key = [43; 32];
        let scope = CursorScope::MemoryHistory {
            source: "source",
            native_id: "record",
            order: MemoryHistoryOrder::Native,
            restore_generation: "restore-one",
            projection_revision: "history-v1:20",
        };
        let token = Cursor {
            through: 20,
            before: 10,
            limit: 20,
        }
        .encode(&key, scope)
        .expect("cursor encodes");
        assert!(Cursor::decode(&token, &key, scope).is_ok());
        for changed in [
            CursorScope::MemoryHistory {
                source: "source",
                native_id: "other",
                order: MemoryHistoryOrder::Native,
                restore_generation: "restore-one",
                projection_revision: "history-v1:20",
            },
            CursorScope::MemoryHistory {
                source: "source",
                native_id: "record",
                order: MemoryHistoryOrder::Receipt,
                restore_generation: "restore-one",
                projection_revision: "history-v1:20",
            },
            CursorScope::MemoryHistory {
                source: "source",
                native_id: "record",
                order: MemoryHistoryOrder::Native,
                restore_generation: "restore-two",
                projection_revision: "history-v1:20",
            },
            CursorScope::MemoryHistory {
                source: "other-tenant",
                native_id: "record",
                order: MemoryHistoryOrder::Native,
                restore_generation: "restore-one",
                projection_revision: "history-v1:20",
            },
            CursorScope::MemoryHistory {
                source: "source",
                native_id: "record",
                order: MemoryHistoryOrder::Native,
                restore_generation: "restore-one",
                projection_revision: "history-v2:20",
            },
        ] {
            assert!(matches!(
                Cursor::decode(&token, &key, changed),
                Err(Error::InvalidCursor)
            ));
        }
    }

    #[test]
    fn reject_a_signed_cursor_with_impossible_positions_or_page_size() {
        let key = [43; 32];
        let scope = CursorScope::Timeline {
            source: "source",
            filter: crate::evidence::EventFilter::ALL,
        };
        for (through, before, limit) in [(0, 1, 1), (5, 0, 1), (5, 6, 1), (5, 5, 0), (5, 5, 101)] {
            let token = Cursor {
                through,
                before,
                limit,
            }
            .encode(&key, scope)
            .expect("cursor encodes");
            assert!(matches!(
                Cursor::decode(&token, &key, scope),
                Err(Error::InvalidCursor)
            ));
        }
    }
}
