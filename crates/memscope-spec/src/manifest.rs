//! Read-only validation of declarations in one local MemSpec project.

mod facts;
mod schema;

use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Display;
use std::fs::{self, File};
use std::io::{self, Read};
use std::path::{Component, Path, PathBuf};

use serde::Deserialize;
use thiserror::Error;
use toml::Spanned;

use self::facts::{FactTable, SchemaFile, check_facts};
use crate::rules::compile_module;
use crate::syntax::{MAX_SOURCE_BYTES, SyntaxError, declaration_name, source_location};

/// Bound the bytes read for a project's declaration file.
const MAX_MANIFEST_BYTES: usize = 64 * 1024;

/// Static results from validating the declared modules and rule bindings.
///
/// These counts describe declarations checked on disk. Approval and
/// assignment to actual Target scopes are separate operations.
#[derive(Debug)]
pub struct ManifestCheck {
    /// Number of modules fully typechecked, including unbound declarations.
    pub modules: usize,
    /// Number of explicit bindings resolved to their selected declarations.
    pub bindings: usize,
    /// Number of restricted JSON Schema declarations checked on disk.
    pub schemas: usize,
    /// Number of independent fact table declarations checked before approval.
    pub fact_tables: usize,
}

/// A diagnostic tied to the manifest or a local source file.
#[derive(Debug, Error)]
#[error("{message}")]
pub struct ManifestError {
    /// File and diagnostic with an adjacent line and column when available.
    message: String,
}

impl ManifestError {
    /// Attach the file path to a local diagnostic.
    fn new(path: &Path, diagnostic: impl Display) -> Self {
        Self {
            message: format!("{}: {diagnostic}", path.display()),
        }
    }

    /// Attach the file path without separating it from a line and column.
    fn positioned(path: &Path, diagnostic: impl Display) -> Self {
        Self {
            message: format!("{}:{diagnostic}", path.display()),
        }
    }
}

/// The supported declaration-only subset of the project manifest.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    /// Manifest language revision from the project configuration.
    language_version: Spanned<u64>,
    /// Explicit module names and their contained source paths.
    modules: BTreeMap<String, Spanned<Module>>,
    /// Binding identifiers and the declarations they select.
    #[serde(default)]
    rules: BTreeMap<String, Spanned<Binding>>,
    /// Schema identifiers and their contained JSON Schema files.
    #[serde(default)]
    schemas: BTreeMap<String, Spanned<SchemaFile>>,
    /// Independent fact table signatures proposed for approval.
    #[serde(default)]
    facts: BTreeMap<String, Spanned<FactTable>>,
}

/// One module declaration.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Module {
    /// Project-relative path to an .mspec source file.
    file: Spanned<PathBuf>,
}

/// One binding declaration with the metadata used by the future approval step.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Binding {
    /// Module selected by the binding.
    module: Spanned<String>,
    /// Rule declaration selected within the module.
    rule: Spanned<String>,
    /// Positive revision of the proposed binding.
    revision: Spanned<u64>,
    /// Declared Target identifier, resolved against deployment data at approval.
    target: Spanned<String>,
    /// Declared rule severity.
    severity: Spanned<String>,
    /// Declared independent source of the rule.
    source: Spanned<String>,
    /// Boundary spelling validated here and interpreted during approval.
    #[serde(rename = "evaluate_at")]
    _evaluate_at: EvaluationBoundary,
}

/// Evaluation boundary spellings recognized by the manifest grammar.
#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum EvaluationBoundary {
    /// The actual committed event.
    Event,
    /// The observed task terminal boundary.
    TaskEnd,
    /// An actual, independently registered checkpoint.
    Checkpoint,
}

/// Why a declared source path could not be resolved.
#[derive(Debug, Error)]
enum SourcePathError {
    /// The declaration or its canonical path violates project containment.
    #[error("expected a project-relative .{extension} file contained in the project")]
    InvalidPath {
        /// Required file extension for the declared source.
        extension: &'static str,
    },
    /// The path obeys the lexical rules but cannot be resolved on disk.
    #[error("cannot resolve {path}: {source}")]
    Resolve {
        /// The path as written in the project manifest.
        path: PathBuf,
        /// The original file-system error.
        source: io::Error,
    },
}

/// Validate a local MemSpec project's declared module, binding, and fact inputs.
///
/// Resolve module paths relative to the directory of the manifest. The check
/// reads bounded local files only, compiles the currently supported TaskResult
/// rules, and checks declared schemas and fact table signatures. It leaves
/// local files and runtime state untouched and grants no authority to facts.
///
/// # Errors
/// Reports unreadable paths, unsupported manifest fields or revisions,
/// compile diagnostics, and missing or invalid binding and fact declarations.
pub fn check_manifest(path: &Path) -> Result<ManifestCheck, ManifestError> {
    let path = path
        .canonicalize()
        .map_err(|error| ManifestError::new(path, error))?;
    let directory = path
        .parent()
        .ok_or_else(|| ManifestError::new(&path, "expected a manifest file"))?;
    let source = read_text(&path, MAX_MANIFEST_BYTES)?;
    let manifest: Manifest =
        toml::from_str(&source).map_err(|error| ManifestError::new(&path, error))?;
    let diagnostic = |offset, message| {
        ManifestError::positioned(&path, SyntaxError::at(&source, offset, message))
    };
    if *manifest.language_version.get_ref() != 1 {
        return Err(diagnostic(
            manifest.language_version.span().start,
            "unsupported language version",
        ));
    }

    let mut symbols = BTreeMap::new();
    let mut source_paths = BTreeSet::new();
    for (name, module) in &manifest.modules {
        if !declaration_name(name) {
            return Err(diagnostic(module.span().start, "invalid module name"));
        }
        let file = &module.get_ref().file;
        let source_path = declared_path(&path, directory, &source, file, "mspec")?;
        if !source_paths.insert(source_path.clone()) {
            return Err(diagnostic(
                file.span().start,
                "module file is already declared",
            ));
        }
        let text = read_text(&source_path, MAX_SOURCE_BYTES)?;
        let declarations = compile_module(&text, Some(name))
            .map_err(|error| ManifestError::positioned(&source_path, error))?;
        symbols.insert(
            name.as_str(),
            declarations
                .iter()
                .map(|rule| rule.name().to_owned())
                .collect::<BTreeSet<_>>(),
        );
    }
    for (name, binding) in &manifest.rules {
        if !declaration_name(name) {
            return Err(diagnostic(
                binding.span().start,
                "invalid rule binding identifier",
            ));
        }
        let binding = binding.get_ref();
        let declared = symbols
            .get(binding.module.get_ref().as_str())
            .ok_or_else(|| {
                diagnostic(
                    binding.module.span().start,
                    "binding refers to an undeclared module",
                )
            })?;
        if !declared.contains(binding.rule.get_ref()) {
            return Err(diagnostic(
                binding.rule.span().start,
                "binding refers to an undeclared rule in the selected module",
            ));
        }
        if *binding.revision.get_ref() == 0 {
            return Err(diagnostic(
                binding.revision.span().start,
                "binding revision must be positive",
            ));
        }
        for field in [&binding.target, &binding.severity, &binding.source] {
            let value = field.get_ref();
            if value.trim().is_empty() || value.chars().any(char::is_control) {
                return Err(diagnostic(
                    field.span().start,
                    "binding metadata must be nonempty text without control characters",
                ));
            }
        }
    }
    check_facts(
        &path,
        directory,
        &source,
        &manifest.schemas,
        &manifest.facts,
    )?;
    Ok(ManifestCheck {
        modules: manifest.modules.len(),
        bindings: manifest.rules.len(),
        schemas: manifest.schemas.len(),
        fact_tables: manifest.facts.len(),
    })
}

/// Resolve a declared file while attaching failures to its manifest field.
fn declared_path(
    manifest: &Path,
    directory: &Path,
    source: &str,
    file: &Spanned<PathBuf>,
    extension: &'static str,
) -> Result<PathBuf, ManifestError> {
    source_path(directory, file.get_ref(), extension).map_err(|error| {
        let (line, column) = source_location(source, file.span().start);
        ManifestError::positioned(manifest, format_args!("{line}:{column}: {error}"))
    })
}

/// Resolve a relative source path and reject traversal and escaping symlinks.
fn source_path(
    directory: &Path,
    file: &Path,
    extension: &'static str,
) -> Result<PathBuf, SourcePathError> {
    if file.extension().is_none_or(|value| value != extension)
        || file
            .components()
            .any(|part| !matches!(part, Component::Normal(_) | Component::CurDir))
    {
        return Err(SourcePathError::InvalidPath { extension });
    }
    let resolved =
        directory
            .join(file)
            .canonicalize()
            .map_err(|source| SourcePathError::Resolve {
                path: file.to_owned(),
                source,
            })?;
    if !resolved.starts_with(directory)
        || resolved.extension().is_none_or(|value| value != extension)
    {
        return Err(SourcePathError::InvalidPath { extension });
    }
    Ok(resolved)
}

/// Read UTF-8 from a regular file without trusting its reported length.
fn read_text(path: &Path, maximum: usize) -> Result<String, ManifestError> {
    let error = |error| ManifestError::new(path, error);
    if !fs::metadata(path).map_err(error)?.is_file() {
        return Err(ManifestError::new(path, "expected a regular file"));
    }
    let mut source = String::new();
    File::open(path)
        .map_err(error)?
        .take(maximum as u64 + 1)
        .read_to_string(&mut source)
        .map_err(error)?;
    if source.len() > maximum {
        return Err(ManifestError::new(path, "file exceeds its byte limit"));
    }
    Ok(source)
}
