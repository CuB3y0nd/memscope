//! Local command for importing a verified snapshot through Core.

use std::env;
use std::error::Error;
use std::fs::File;
use std::io::Read;
use std::path::Path;

/// Submit a local manifest and its artifacts to Core and print the import receipt.
///
/// # Errors
/// Reports unreadable, invalid or oversized manifests, missing database
/// configuration, and failures to verify or record the snapshot.
pub(super) fn import(manifest: &Path, artifact_dir: &Path) -> Result<(), Box<dyn Error>> {
    const MAX_MANIFEST_BYTES: usize = 64 * 1024;
    let mut input = File::open(manifest)?.take(MAX_MANIFEST_BYTES as u64 + 1);
    let mut bytes = Vec::new();
    input.read_to_end(&mut bytes)?;
    if bytes.len() > MAX_MANIFEST_BYTES {
        return Err("snapshot manifest exceeds 64 KiB".into());
    }
    let receipt =
        tokio::runtime::Runtime::new()?.block_on(memscope_core::memory::import_snapshot(
            &env::var("DATABASE_URL")?,
            serde_json::from_slice(&bytes)?,
            artifact_dir,
        ))?;
    println!("{}", serde_json::to_string(&receipt)?);
    Ok(())
}
