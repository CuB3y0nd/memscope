//! Resolve bounded JSON Pointers in the original task input bytes.

use std::borrow::Cow;
use std::collections::BTreeMap;
use std::fmt;

use serde::de::{MapAccess, Visitor};
use serde::{Deserialize, Deserializer};
use serde_json::value::RawValue;

/// Maximum length of one field selector in UTF-8 bytes.
const MAX_POINTER_BYTES: usize = 256;
/// Maximum number of original keys or indices traversed by one selector.
const MAX_POINTER_COMPONENTS: usize = 8;

/// Require a bounded nonempty RFC 6901 string pointer.
pub(super) fn valid_pointer(pointer: &str) -> bool {
    pointer.starts_with('/')
        && pointer.len() <= MAX_POINTER_BYTES
        && !pointer.contains('\0')
        && pointer.bytes().filter(|&byte| byte == b'/').count() <= MAX_POINTER_COMPONENTS
        && pointer
            .match_indices('~')
            .all(|(index, _)| matches!(pointer.as_bytes().get(index + 1), Some(b'0' | b'1')))
}

/// Read only the exact string at the supplied pointer in the frozen document.
///
/// Reject ambiguous object paths and noncanonical array indices. Object keys
/// remain literal, including empty keys and keys that resemble array indices.
pub(super) fn string_at(document: &RawValue, pointer: &str) -> Option<String> {
    let mut selected = document;
    for component in pointer.strip_prefix('/')?.split('/') {
        let key = if component.contains('~') {
            Cow::Owned(component.replace("~1", "/").replace("~0", "~"))
        } else {
            Cow::Borrowed(component)
        };
        selected = match selected.get().as_bytes().first()? {
            b'{' => *serde_json::from_str::<UniqueObject<'_>>(selected.get())
                .ok()?
                .0
                .get(key.as_ref())?,
            b'[' => {
                let index = array_index(&key)?;
                *serde_json::from_str::<Vec<&RawValue>>(selected.get())
                    .ok()?
                    .get(index)?
            }
            _ => return None,
        };
    }
    serde_json::from_str(selected.get()).ok()
}

/// Decode an unsigned ASCII array index without leading zeroes.
fn array_index(value: &str) -> Option<usize> {
    if (value.starts_with('0') && value != "0") || !value.bytes().all(|byte| byte.is_ascii_digit())
    {
        return None;
    }
    value.parse().ok()
}

/// A traversed JSON object whose keys cannot compete for one evidence slot.
struct UniqueObject<'a>(BTreeMap<String, &'a RawValue>);

impl<'de> Deserialize<'de> for UniqueObject<'de> {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        deserializer.deserialize_map(UniqueObjectVisitor)
    }
}

/// Reject duplicate object keys before one can overwrite another value.
struct UniqueObjectVisitor;

impl<'de> Visitor<'de> for UniqueObjectVisitor {
    type Value = UniqueObject<'de>;

    fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str("an object with distinct property names")
    }

    fn visit_map<A: MapAccess<'de>>(self, mut access: A) -> Result<Self::Value, A::Error> {
        let mut fields = BTreeMap::new();
        while let Some((key, value)) = access.next_entry()? {
            if fields.insert(key, value).is_some() {
                return Err(serde::de::Error::custom("ambiguous duplicate property"));
            }
        }
        Ok(UniqueObject(fields))
    }
}
