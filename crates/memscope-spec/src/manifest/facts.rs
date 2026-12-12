//! Static declarations of independent fact tables and their value schemas.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use serde::Deserialize;
use toml::Spanned;

use super::schema::{check_schema, fact_key_type};
use super::{ManifestError, declared_path, read_text};
use crate::syntax::{SyntaxError, identifier, word_name};

/// Bound local JSON Schema reads independently of the size of fact snapshots.
const MAX_SCHEMA_BYTES: usize = 256 * 1024;

/// A named schema declared in the local MemSpec manifest.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct SchemaFile {
    /// Project-relative path to the restricted JSON Schema.
    file: Spanned<PathBuf>,
}

/// A typed fact table signature before independent source approval.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct FactTable {
    /// Named fields in the static lookup key and their MemSpec types.
    key: Spanned<BTreeMap<String, Spanned<String>>>,
    /// Value schema declared in the same project manifest.
    schema: Spanned<String>,
    /// Claimed independent source, to be resolved separately during approval.
    source: Spanned<String>,
}

/// Check every declared schema and the signatures of tables that reference them.
///
/// This local check never imports rows, verifies referenced objects, binds an
/// authority, or exposes data to a Target.
pub(super) fn check_facts(
    manifest: &Path,
    directory: &Path,
    source: &str,
    schemas: &BTreeMap<String, Spanned<SchemaFile>>,
    tables: &BTreeMap<String, Spanned<FactTable>>,
) -> Result<(), ManifestError> {
    let at = |offset, message| {
        ManifestError::positioned(manifest, SyntaxError::at(source, offset, message))
    };
    let mut schema_paths = BTreeSet::new();
    for (name, schema) in schemas {
        if !identifier(name) {
            return Err(at(schema.span().start, "invalid schema name"));
        }
        let file = &schema.get_ref().file;
        let path = declared_path(manifest, directory, source, file, "json")?;
        if !schema_paths.insert(path.clone()) {
            return Err(at(file.span().start, "schema file is already declared"));
        }
        let source = read_text(&path, MAX_SCHEMA_BYTES)?;
        check_schema(&source).map_err(|error| ManifestError::new(&path, error))?;
    }
    for (name, table) in tables {
        if !identifier(name) {
            return Err(at(table.span().start, "invalid fact table name"));
        }
        let table = table.get_ref();
        if !schemas.contains_key(table.schema.get_ref()) {
            return Err(at(
                table.schema.span().start,
                "fact table refers to an undeclared schema",
            ));
        }
        if table.key.get_ref().is_empty() {
            return Err(at(
                table.key.span().start,
                "fact table key must name fields",
            ));
        }
        for (field, kind) in table.key.get_ref() {
            if !word_name(field) {
                return Err(at(kind.span().start, "invalid fact table key field name"));
            }
            if !fact_key_type(kind.get_ref()) {
                return Err(at(kind.span().start, "unknown fact table key type"));
            }
        }
        let identity = table.source.get_ref();
        if identity.trim().is_empty() || identity.chars().any(char::is_control) {
            return Err(at(
                table.source.span().start,
                "fact table source must be nonempty text without control characters",
            ));
        }
    }
    Ok(())
}
