//! Filesystem effects of formatting through the public CLI.

use super::invoke;

#[test]
fn formats_only_spec_files_and_check_never_writes() {
    let directory = std::env::temp_dir().join(format!("memscope-fmt-{}", uuid::Uuid::new_v4()));
    std::fs::create_dir(&directory).expect("create formatter fixture");
    let file = directory.join("rule.mspec");
    let other = directory.join("notes.txt");
    let invalid = directory.join("z-invalid.mspec");
    let source = "rule ok{on Retrieval as e;require true;}\n";
    std::fs::write(&file, source).expect("write unformatted source");
    std::fs::write(&other, "unrelated").expect("write unrelated file");
    let directory_name = directory.to_str().expect("UTF-8 fixture path");
    let check = invoke(&["spec", "fmt", "--check", directory_name]);
    assert!(!check.status.success());
    assert!(String::from_utf8_lossy(&check.stderr).contains("rule.mspec"));
    assert_eq!(
        std::fs::read_to_string(&file).expect("read original"),
        source
    );

    std::fs::write(&invalid, "rule invalid {").expect("write malformed source");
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
        std::fs::read_to_string(file).expect("read canonical source"),
        "rule ok {\n    on Retrieval as e;\n\n    require true;\n}\n"
    );
    assert_eq!(
        std::fs::read_to_string(other).expect("read unrelated file"),
        "unrelated"
    );
    std::fs::remove_dir_all(directory).expect("remove formatter fixture");
}
