//! Read bounded structured input for local CLI commands.

use std::error::Error;
use std::fs::{self, File};
use std::io::{self, Read};
use std::path::Path;

use serde::de::DeserializeOwned;

/// Read one bounded local JSON document from a regular file or stdin.
///
/// # Errors
/// Rejects malformed JSON, nonregular paths and inputs over the local limit.
pub(super) fn read_json<T: DeserializeOwned>(path: &Path) -> Result<T, Box<dyn Error>> {
    const MAX_JSON_BYTES: u64 = 256 * 1024;
    let mut data = Vec::new();
    if path == Path::new("-") {
        io::stdin()
            .lock()
            .take(MAX_JSON_BYTES + 1)
            .read_to_end(&mut data)?;
    } else {
        if !fs::symlink_metadata(path)?.is_file() {
            return Err("expected one regular JSON file".into());
        }
        File::open(path)?
            .take(MAX_JSON_BYTES + 1)
            .read_to_end(&mut data)?;
    }
    if data.len() as u64 > MAX_JSON_BYTES {
        return Err("JSON input exceeds 256 KiB".into());
    }
    Ok(serde_json::from_slice(&data)?)
}
