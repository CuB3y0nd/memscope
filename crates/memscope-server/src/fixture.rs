//! Read-only inspection of local contract fixtures.

use std::collections::BTreeMap;
use std::error::Error;
use std::fs;
use std::io::{self, Write};
use std::path::Path;

use memscope_protocol::{MemoryRef, MemoryVersion};
use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Deserialize)]
struct Fixture {
    schema_version: u32,
    versions: Vec<MemoryVersion>,
    content_objects: Vec<ContentObject>,
}

#[derive(Deserialize)]
struct ContentObject {
    id: String,
    value: Value,
}

#[derive(Serialize)]
struct Inspection<'a> {
    version: &'a MemoryVersion,
    #[serde(skip_serializing_if = "Option::is_none")]
    captured_content: Option<&'a Value>,
}

/// Writes the exact version selected by a JSON `MemoryRef` and any captured content to stdout.
///
/// # Errors
///
/// Returns an error if the fixture or reference is invalid, the selected version or referenced
/// content object is missing, references conflict, or reading or writing fails.
pub(crate) fn inspect_memory(path: &Path, reference: &str) -> Result<(), Box<dyn Error>> {
    let reference: MemoryRef = serde_json::from_str(reference)?;
    let fixture: Fixture = serde_json::from_slice(&fs::read(path)?)?;
    if fixture.schema_version != 1 {
        return Err("unsupported fixture schema version".into());
    }

    let mut matches = fixture
        .versions
        .iter()
        .filter(|version| version.reference == reference);
    let version = matches.next().ok_or("memory version absent from fixture")?;
    if matches.next().is_some() {
        return Err("fixture contains duplicate memory references".into());
    }
    if version.captured_by.source_id != version.reference.key.source_id {
        return Err("memory version and capture event have different sources".into());
    }

    let mut content_objects = BTreeMap::new();
    for object in fixture.content_objects {
        if content_objects.insert(object.id, object.value).is_some() {
            return Err("fixture contains duplicate content references".into());
        }
    }
    let captured_content = version
        .content
        .content_ref()
        .map(|id| content_objects.get(id).ok_or("missing captured content"))
        .transpose()?;
    let mut stdout = io::stdout().lock();
    serde_json::to_writer_pretty(
        &mut stdout,
        &Inspection {
            version,
            captured_content,
        },
    )?;
    writeln!(stdout)?;
    Ok(())
}
