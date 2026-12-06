//! Authenticated continuation tokens for historical memory uses.

use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use hmac::{KeyInit, Mac, SimpleHmac};
use sha2::Sha256;

use crate::{Error, SOURCE};

pub(super) const MAX_PAGE_SIZE: u8 = 100;
const PAYLOAD_LEN: usize = 17;
const TAG_LEN: usize = 32;

pub(super) struct Cursor {
    pub through: i64,
    pub before: i64,
    pub limit: u8,
}

impl Cursor {
    pub fn encode(&self, key: &[u8; 32], version: &str) -> Result<String, Error> {
        let mut payload = Vec::with_capacity(PAYLOAD_LEN + TAG_LEN);
        payload.extend_from_slice(&self.through.to_be_bytes());
        payload.extend_from_slice(&self.before.to_be_bytes());
        payload.push(self.limit);
        let tag = signature(key, version, &payload)?.finalize().into_bytes();
        payload.extend_from_slice(&tag);
        Ok(URL_SAFE_NO_PAD.encode(payload))
    }

    pub fn decode(token: &str, key: &[u8; 32], version: &str) -> Result<Self, Error> {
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
        signature(key, version, payload)?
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

fn signature(key: &[u8; 32], version: &str, payload: &[u8]) -> Result<SimpleHmac<Sha256>, Error> {
    let mut mac = SimpleHmac::new_from_slice(key).map_err(|_| Error::InvalidCursor)?;
    mac.update(b"memory-uses-page\0");
    mac.update(SOURCE.as_bytes());
    mac.update(b"\0");
    mac.update(version.as_bytes());
    mac.update(b"\0");
    mac.update(payload);
    Ok(mac)
}

#[cfg(test)]
mod tests {
    use super::{Cursor, Error};

    #[test]
    fn continuation_preserves_bigint_boundaries_and_requires_the_original_scope() {
        let key = [43; 32];
        let cursor = Cursor {
            through: i64::MAX,
            before: (1 << 53) + 1,
            limit: 100,
        };
        let token = cursor.encode(&key, "version").expect("cursor encodes");
        let decoded = Cursor::decode(&token, &key, "version").expect("cursor decodes");
        assert_eq!(decoded.through, i64::MAX);
        assert_eq!(decoded.before, (1 << 53) + 1);
        assert_eq!(decoded.limit, 100);
        assert!(matches!(
            Cursor::decode(&token, &[42; 32], "version"),
            Err(Error::InvalidCursor)
        ));
        assert!(matches!(
            Cursor::decode(&token, &key, "another"),
            Err(Error::InvalidCursor)
        ));
    }

    #[test]
    fn reject_a_signed_cursor_with_impossible_positions_or_page_size() {
        let key = [43; 32];
        for (through, before, limit) in [(0, 1, 1), (5, 0, 1), (5, 6, 1), (5, 5, 0), (5, 5, 101)] {
            let token = Cursor {
                through,
                before,
                limit,
            }
            .encode(&key, "version")
            .expect("cursor encodes");
            assert!(matches!(
                Cursor::decode(&token, &key, "version"),
                Err(Error::InvalidCursor)
            ));
        }
    }
}
