//! Local manifest checks exercised through the public command.

mod facts;

use std::fs;
use std::os::unix::fs::symlink;
use std::path::PathBuf;
use std::process::Output;

use super::invoke;

const FIRST_MODULE: &str = "rule complete { on TaskResult as task; require task.payload.outcome == TaskOutcome.Completed; }\n";
const SECOND_MODULE: &str = "rule complete { on TaskResult as task; require false; }\n";
const MANIFEST: &str = r#"language_version = 1

[modules.completion]
file = "rules/terminal.mspec"

[modules.other]
file = "rules/independent.mspec"

[rules.task_completion]
module = "completion"
rule = "complete"
revision = 2
target = "reference-target"
severity = "high"
source = "independent-task-contract"
evaluate_at = "event"
"#;

/// Private manifest and module files, removed once each test ends.
struct Project(PathBuf);

impl Project {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!("memscope-check-{}", uuid::Uuid::new_v4()));
        fs::create_dir(&path).expect("create unique project");
        let project = Self(path);
        fs::create_dir(project.0.join("rules")).expect("create module directory");
        fs::write(project.0.join("rules/terminal.mspec"), FIRST_MODULE)
            .expect("write terminal rule");
        fs::write(project.0.join("rules/independent.mspec"), SECOND_MODULE)
            .expect("write other rule");
        project
    }

    fn check(&self, manifest: &str) -> Output {
        let path = self.0.join("memscope.toml");
        fs::write(&path, manifest).expect("write checked manifest");
        invoke(&[
            "spec",
            "check",
            "--manifest",
            path.to_str().expect("UTF-8 fixture path"),
        ])
    }
}

impl Drop for Project {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn checks_explicit_bindings_without_writing_or_running_rules() {
    let project = Project::new();
    let output = project.check(MANIFEST);
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(
        output.stdout,
        b"Modules checked: 2\nRule bindings checked: 1\nSchemas checked: 0\nFact tables checked: 0\n"
    );
    assert_eq!(
        fs::read_to_string(project.0.join("memscope.toml")).expect("read manifest"),
        MANIFEST
    );
    assert_eq!(
        fs::read_to_string(project.0.join("rules/terminal.mspec")).expect("read checked source"),
        FIRST_MODULE,
    );
}

#[test]
fn requires_the_rule_in_the_selected_module() {
    let project = Project::new();
    fs::write(
        project.0.join("rules/independent.mspec"),
        "rule different { on TaskResult as task; require true; }",
    )
    .expect("replace second rule");
    let wrong_module = MANIFEST.replace("module = \"completion\"", "module = \"other\"");
    let output = project.check(&wrong_module);
    assert!(!output.status.success());
    let message = String::from_utf8_lossy(&output.stderr);
    assert!(message.contains("memscope.toml:11:"), "{message}");
    assert!(
        message.contains("undeclared rule in the selected module"),
        "{message}"
    );

    let absent_module = MANIFEST.replace("module = \"completion\"", "module = \"absent\"");
    let output = project.check(&absent_module);
    assert!(!output.status.success());
    assert!(String::from_utf8_lossy(&output.stderr).contains("undeclared module"));
}

#[test]
fn checks_loaded_modules_even_when_a_rule_has_no_binding() {
    let project = Project::new();
    fs::write(
        project.0.join("rules/independent.mspec"),
        "rule complete { on TaskResult as event; require event.payload.outcome == true; }",
    )
    .expect("write an invalid unbound rule");
    let output = project.check(MANIFEST);
    assert!(!output.status.success());
    let message = String::from_utf8_lossy(&output.stderr);
    assert!(message.contains("independent.mspec:1:"), "{message}");
}

#[test]
fn rejects_parent_absolute_and_symlink_escape_paths() {
    let project = Project::new();
    let outside = Project::new();
    let external_rule = outside.0.join("rules/terminal.mspec");
    symlink(&external_rule, project.0.join("rules/escape.mspec")).expect("create escaping link");
    for invalid in [
        format!(
            "../{}/rules/terminal.mspec",
            outside.0.file_name().expect("directory").display()
        ),
        external_rule.display().to_string(),
        "rules/escape.mspec".to_owned(),
    ] {
        let output = project.check(&MANIFEST.replace("rules/terminal.mspec", &invalid));
        assert!(!output.status.success());
        let message = String::from_utf8_lossy(&output.stderr);
        assert!(message.contains("memscope.toml:4:"), "{message}");
        assert!(message.contains("contained in the project"), "{message}");
    }
}

#[test]
fn reports_the_location_and_io_error_for_a_missing_module() {
    let project = Project::new();
    let manifest = MANIFEST.replace("rules/terminal.mspec", "rules/missing.mspec");
    let output = project.check(&manifest);
    assert!(!output.status.success());
    let message = String::from_utf8_lossy(&output.stderr);
    assert!(message.contains("memscope.toml:4:"), "{message}");
    assert!(message.contains("rules/missing.mspec"), "{message}");
    assert!(message.contains("os error 2"), "{message}");
}

#[test]
fn module_name_cannot_shadow_a_declaration_or_subject_alias() {
    let project = Project::new();
    for name in ["complete", "task"] {
        let manifest = MANIFEST.replace("completion", name);
        let output = project.check(&manifest);
        assert!(!output.status.success());
        let message = String::from_utf8_lossy(&output.stderr);
        assert!(message.contains("terminal.mspec:1:"), "{message}");
        assert!(message.contains("shadows the module name"), "{message}");
    }
}

#[test]
fn rejects_two_module_names_for_one_canonical_file() {
    let project = Project::new();
    symlink(
        project.0.join("rules/terminal.mspec"),
        project.0.join("rules/alias.mspec"),
    )
    .expect("create a second path to the same module");
    let manifest = MANIFEST.replace("rules/independent.mspec", "rules/alias.mspec");
    let output = project.check(&manifest);
    assert!(!output.status.success());
    let message = String::from_utf8_lossy(&output.stderr);
    assert!(
        message.contains("module file is already declared"),
        "{message}"
    );
}

#[test]
fn rejects_unsupported_shapes_and_invalid_configurations() {
    let project = Project::new();
    let cases = [
        (
            MANIFEST.replace("language_version = 1", "language_version = 2"),
            "unsupported language version",
        ),
        (
            MANIFEST.replace("[modules.completion]", "[modules.schemas]"),
            "invalid module name",
        ),
        (
            MANIFEST.replace("[rules.task_completion]", "[rules.when]"),
            "invalid rule binding identifier",
        ),
        (
            MANIFEST.replace("revision = 2", "revision = 0"),
            "revision must be positive",
        ),
        (
            MANIFEST.replace("evaluate_at = \"event\"", "evaluate_at = \"startup\""),
            "unknown variant",
        ),
        (
            format!("{MANIFEST}\n[facts.retention]\nsource = \"other\"\n"),
            "missing field",
        ),
        (
            MANIFEST.replace("revision = 2", "revision = 2\nrevision = 3"),
            "duplicate key",
        ),
    ];
    for (manifest, expected) in cases {
        let output = project.check(&manifest);
        assert!(!output.status.success());
        let message = String::from_utf8_lossy(&output.stderr);
        assert!(message.contains(expected), "{message}");
    }
}

#[test]
fn bounds_both_manifest_and_module_reads() {
    let project = Project::new();
    let oversized_manifest = format!("{MANIFEST}\n#{}", "x".repeat(64 * 1024));
    let output = project.check(&oversized_manifest);
    assert!(!output.status.success());
    assert!(
        String::from_utf8_lossy(&output.stderr)
            .contains("memscope.toml: file exceeds its byte limit")
    );

    fs::write(
        project.0.join("rules/terminal.mspec"),
        " ".repeat(256 * 1024 + 1),
    )
    .expect("write an oversized module");
    let output = project.check(MANIFEST);
    assert!(!output.status.success());
    assert!(
        String::from_utf8_lossy(&output.stderr)
            .contains("terminal.mspec: file exceeds its byte limit")
    );
}
