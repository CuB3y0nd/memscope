//! Local Journal registration for an already qualified single writer.

use std::fs::OpenOptions;
use std::io::Write;
use std::path::Path;

use memscope_core::NativeWriteScope;

#[cfg(unix)]
use std::os::unix::fs::OpenOptionsExt;

/// Create a private registration for a qualified isolated writer.
///
/// Core assigns a new lifecycle to the named native scope. The command writes
/// only the local registration file that `memscope serve` can load.
///
/// # Errors
/// Rejects invalid scope identifiers, existing files, and file write failures.
pub(super) fn prepare(
    native_scope: String,
    output: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let registration = NativeWriteScope::prepare(native_scope)?;
    let mut bytes = serde_json::to_vec_pretty(&registration)?;
    bytes.push(b'\n');
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    options.mode(0o600);
    options.open(output)?.write_all(&bytes)?;
    Ok(())
}
