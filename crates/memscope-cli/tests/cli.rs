//! Verifies discovery and validation at the public command line.

use std::process::{Command, Output};

fn invoke(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_memscope"))
        .args(args)
        .env_remove("DATABASE_URL")
        .output()
        .expect("run memscope")
}

#[test]
fn advertises_the_public_commands_and_binary_version() {
    let output = invoke(&["--help"]);
    assert!(output.status.success());
    assert!(output.stderr.is_empty());
    let help = String::from_utf8(output.stdout).expect("help text");
    assert!(help.contains("Usage: memscope"));
    for command in ["serve", "spec", "snapshot", "native-write-scope"] {
        assert!(help.contains(command));
    }

    let output = invoke(&["--version"]);
    assert!(output.status.success());
    assert_eq!(
        output.stdout,
        format!("memscope {}\n", env!("CARGO_PKG_VERSION")).as_bytes()
    );
}

#[test]
fn shows_local_deployment_options_without_opening_the_journal() {
    let output = invoke(&["serve", "--help"]);
    assert!(output.status.success());
    let help = String::from_utf8(output.stdout).expect("serve help");
    assert!(help.contains("--listen"));
    assert!(help.contains("--web-dir"));
    assert!(help.contains("--capture-config"));
    assert!(help.contains("--native-write-registration"));
    assert!(help.contains("127.0.0.1:5700"));
}

#[test]
fn rejects_non_loopback_listeners_before_opening_the_journal() {
    let output = invoke(&["serve", "--listen", "0.0.0.0:5700"]);
    assert_eq!(output.status.code(), Some(1));
    assert!(output.stdout.is_empty());
    assert!(String::from_utf8_lossy(&output.stderr).contains("requires a loopback listen address"));
}

#[test]
fn shows_snapshot_import_arguments_without_opening_the_journal() {
    let output = invoke(&["snapshot", "import", "--help"]);
    assert!(output.status.success());
    assert!(output.stderr.is_empty());
    let help = String::from_utf8(output.stdout).expect("help text");
    assert!(help.contains("memscope snapshot import"));
    assert!(help.contains("--manifest <FILE>"));
    assert!(help.contains("--artifact-dir <DIR>"));
    assert!(help.contains("DATABASE_URL"));
}

#[test]
fn reports_missing_and_unknown_flags_on_standard_error() {
    let missing = invoke(&["snapshot", "import", "--manifest", "snapshot.json"]);
    assert_eq!(missing.status.code(), Some(2));
    assert!(missing.stdout.is_empty());
    assert!(String::from_utf8_lossy(&missing.stderr).contains("--artifact-dir"));

    let unknown = invoke(&["spec", "fmt", "--unknown"]);
    assert_eq!(unknown.status.code(), Some(2));
    assert!(unknown.stdout.is_empty());
    assert!(String::from_utf8_lossy(&unknown.stderr).contains("--unknown"));
}

#[test]
fn formats_only_spec_files_and_check_never_writes() {
    let directory = std::env::temp_dir().join(format!("memscope-fmt-{}", uuid::Uuid::new_v4()));
    std::fs::create_dir(&directory).expect("create formatter fixture");
    let file = directory.join("rule.mspec");
    let other = directory.join("notes.txt");
    let invalid = directory.join("z-invalid.mspec");
    let source = "rule ok{on Retrieval as e;require true;}\n";
    std::fs::write(&file, source).expect("write unformatted module");
    std::fs::write(&other, "unrelated").expect("write non-module");
    let directory_name = directory.to_str().expect("UTF-8 fixture path");
    let check = invoke(&["spec", "fmt", "--check", directory_name]);
    assert!(!check.status.success());
    assert!(String::from_utf8_lossy(&check.stderr).contains("rule.mspec"));
    assert_eq!(
        std::fs::read_to_string(&file).expect("read original"),
        source
    );

    std::fs::write(&invalid, "rule invalid {").expect("write malformed module");
    let failed = invoke(&["spec", "fmt", directory_name]);
    assert!(!failed.status.success());
    assert!(String::from_utf8_lossy(&failed.stderr).contains("z-invalid.mspec:1:"));
    assert_eq!(
        std::fs::read_to_string(&file).expect("read original"),
        source
    );
    std::fs::remove_file(invalid).expect("remove malformed fixture");

    let written = invoke(&["spec", "fmt", directory_name]);
    assert!(written.status.success());
    assert!(
        invoke(&["spec", "fmt", "--check", directory_name])
            .status
            .success()
    );
    assert_eq!(
        std::fs::read_to_string(file).expect("read canonical module"),
        "rule ok {\n    on Retrieval as e;\n\n    require true;\n}\n"
    );
    assert_eq!(
        std::fs::read_to_string(other).expect("read unrelated file"),
        "unrelated"
    );
    std::fs::remove_dir_all(directory).expect("remove formatter fixture");
}
