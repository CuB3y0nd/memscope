//! Local commands for checking and formatting MemSpec source.

use std::collections::BTreeSet;
use std::error::Error;
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};

use memscope_spec::{MAX_SOURCE_BYTES, check_manifest, format_source};

/// Print counts of the declarations checked in the local manifest.
///
/// # Errors
/// Reports file, manifest, compilation, and static binding diagnostics.
pub(super) fn check(manifest: &Path) -> Result<(), Box<dyn Error>> {
    let result = check_manifest(manifest)?;
    println!("Modules checked: {}", result.modules);
    println!("Rule bindings checked: {}", result.bindings);
    println!("Schemas checked: {}", result.schemas);
    println!("Fact tables checked: {}", result.fact_tables);
    Ok(())
}

/// Validate selected files or replace their contents with canonical formatting.
///
/// # Errors
///
/// Reports malformed modules, input or output failure, or differences in check mode.
pub(super) fn format(paths: &[PathBuf], check: bool) -> Result<(), Box<dyn Error>> {
    let mut files = BTreeSet::new();
    for path in paths {
        collect(path, &mut files)?;
    }
    if files.is_empty() {
        return Err("no .mspec files found".into());
    }
    let mut changes = Vec::new();
    for path in files {
        let mut source = String::new();
        File::open(&path)?
            .take(MAX_SOURCE_BYTES as u64 + 1)
            .read_to_string(&mut source)
            .map_err(|error| format!("{}: {error}", path.display()))?;
        let formatted =
            format_source(&source).map_err(|error| format!("{}:{error}", path.display()))?;
        if formatted != source {
            changes.push((path, formatted));
        }
    }
    if check && !changes.is_empty() {
        let names = changes
            .iter()
            .map(|(path, _)| path.display().to_string())
            .collect::<Vec<_>>();
        return Err(format!("formatting required: {}", names.join(", ")).into());
    }
    for (path, formatted) in changes {
        replace(&path, &formatted)?;
    }
    Ok(())
}

/// Collect explicit source files and recursively selected directory contents.
fn collect(path: &Path, files: &mut BTreeSet<PathBuf>) -> Result<(), Box<dyn Error>> {
    let metadata = fs::symlink_metadata(path)?;
    if metadata.is_file()
        && path
            .extension()
            .is_some_and(|extension| extension == "mspec")
    {
        files.insert(path.to_path_buf());
    } else if metadata.is_dir() {
        for entry in fs::read_dir(path)? {
            let entry = entry?;
            let kind = entry.file_type()?;
            if kind.is_dir()
                || (kind.is_file()
                    && entry
                        .path()
                        .extension()
                        .is_some_and(|extension| extension == "mspec"))
            {
                collect(&entry.path(), files)?;
            }
        }
    } else {
        return Err(format!(
            "{}: expected a regular .mspec file or directory",
            path.display()
        )
        .into());
    }
    Ok(())
}

/// Replace one formatted module atomically without creating a lasting second copy.
fn replace(path: &Path, formatted: &str) -> Result<(), Box<dyn Error>> {
    let temporary = path.with_file_name(format!(".memscope-{}.tmp", uuid::Uuid::new_v4()));
    let mut output = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&temporary)?;
    let result = (|| {
        output.write_all(formatted.as_bytes())?;
        output.set_permissions(fs::metadata(path)?.permissions())?;
        drop(output);
        fs::rename(&temporary, path)
    })();
    if result.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    result?;
    Ok(())
}
