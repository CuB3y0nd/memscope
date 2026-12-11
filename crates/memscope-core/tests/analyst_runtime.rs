//! Analyst relay admission through the public runtime operation.

use std::fs;
use std::os::unix::{fs::symlink, net::UnixListener};

use memscope_core::analyst::{AnalystRuntime, AnalystRuntimeError};
use uuid::Uuid;

/// An image ID which validates without connecting to Docker.
const IMAGE_ID: &str = "sha256:0000000000000000000000000000000000000000000000000000000000000000";

#[tokio::test]
async fn rejects_directories_and_symlinks_as_relay_paths() {
    let directory = std::env::temp_dir().join(format!("memscope-analyst-relay-{}", Uuid::new_v4()));
    fs::create_dir(&directory).expect("create temporary directory");
    let endpoint = directory.join("relay.sock");
    let _listener = UnixListener::bind(&endpoint).expect("bind Unix socket");
    let alias = directory.join("alias.sock");
    symlink(&endpoint, &alias).expect("create socket alias");

    for relay in [&directory, &alias] {
        let runtime = AnalystRuntime::new(IMAGE_ID, Uuid::new_v4()).expect("prepare runtime");
        let result = runtime
            .run(relay, |_| Box::pin(async { Ok::<(), std::io::Error>(()) }))
            .await;
        assert!(
            matches!(result, Err(AnalystRuntimeError::Relay(_))),
            "{relay:?}: {result:?}"
        );
    }

    fs::remove_dir_all(directory).expect("remove temporary directory");
}
