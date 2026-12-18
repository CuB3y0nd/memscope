//! Command discovery and validation before connecting to the Journal.

use super::invoke;

#[test]
fn advertises_the_public_commands_and_binary_version() {
    let output = invoke(&["--help"]);
    assert!(output.status.success());
    assert!(output.stderr.is_empty());
    let help = String::from_utf8(output.stdout).expect("help text");
    assert!(help.contains("Usage: memscope"));
    for command in [
        "serve",
        "check",
        "experiment",
        "repair",
        "snapshot",
        "native-write-scope",
    ] {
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

    let unknown = invoke(&["check", "approve", "--unknown"]);
    assert_eq!(unknown.status.code(), Some(2));
    assert!(unknown.stdout.is_empty());
    assert!(String::from_utf8_lossy(&unknown.stderr).contains("--unknown"));
}
