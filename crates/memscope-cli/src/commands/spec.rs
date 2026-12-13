//! Local MemSpec source tools and rule administration.

mod administration;
pub(super) mod fixtures;

pub(super) use administration::RuleAction;

use std::collections::BTreeSet;
use std::error::Error;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};

use memscope_spec::{MAX_SOURCE_BYTES, compile_source, format_source};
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

/// Check one regular source file and report only static declarations and dependencies.
///
/// # Errors
///
/// Rejects non-source paths, invalid UTF-8, oversized input and compile diagnostics.
pub(super) fn check(file: &Path) -> Result<(), Box<dyn Error>> {
    if !fs::symlink_metadata(file)?.is_file() || !has_source_extension(file) {
        return Err(format!("{}: expected one regular .mspec file", file.display()).into());
    }
    let source = read_source(file)?;
    let rules = compile_source(&source).map_err(|error| format!("{}:{error}", file.display()))?;
    println!("Static check passed. No rules were activated or evaluated.");
    for rule in rules {
        println!("{} on {}", rule.name(), rule.subject());
        if rule.requires_resolver() {
            println!("  CAPABILITY_GAP: requires a runtime evidence or evaluation resolver.");
        }
        if let Some(parameter) = rule.parameter() {
            println!("  Input: {parameter}: Collection<String>");
        }
        for (run, kind) in rule.event_queries() {
            println!("  Reads {kind} events for {run}");
        }
        for primitive in rule.primitives() {
            println!("  Uses: {primitive}");
        }
    }
    Ok(())
}

/// Read at most one byte beyond the compiler budget so large files fail before parsing.
fn read_source(path: &Path) -> Result<String, Box<dyn Error>> {
    let mut bytes = Vec::new();
    File::open(path)?
        .take(MAX_SOURCE_BYTES as u64 + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() > MAX_SOURCE_BYTES {
        return Err(format!(
            "{}: MSPEC_LIMIT: source exceeds {MAX_SOURCE_BYTES} bytes",
            path.display()
        )
        .into());
    }
    String::from_utf8(bytes).map_err(|error| {
        let diagnostic = memscope_spec::SourceError::encoding(&error);
        format!(
            "{}:{diagnostic} at byte {}",
            path.display(),
            diagnostic.span.start
        )
        .into()
    })
}

/// Restrict filesystem discovery and explicit inputs to the same suffix.
fn has_source_extension(path: &Path) -> bool {
    path.extension()
        .is_some_and(|extension| extension == "mspec")
}

/// Validate selected files or replace their contents with canonical formatting.
///
/// # Errors
///
/// Reports invalid syntax, input or output failure, or differences in check mode.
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
        let source = read_source(&path)?;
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
    if metadata.is_file() && has_source_extension(path) {
        files.insert(path.to_path_buf());
    } else if metadata.is_dir() {
        for entry in fs::read_dir(path)? {
            let entry = entry?;
            let kind = entry.file_type()?;
            if kind.is_dir() || (kind.is_file() && has_source_extension(&entry.path())) {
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

/// Replace one formatted source file atomically without creating a lasting second copy.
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
