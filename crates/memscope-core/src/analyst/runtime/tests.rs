//! Lifecycle and socket checks that use private runtime fixtures.

use std::io;
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::UnixListener;
use std::path::Path;
use std::time::{Duration, SystemTime};

use serde_json::Value;
use tokio::time;
use uuid::Uuid;

use super::AnalystRuntime;
use super::container::{MEMORY_BYTES, RELAY_TARGET, same_mount_source, validate_relay};

const IMAGE_ID: &str = "sha256:0000000000000000000000000000000000000000000000000000000000000000";

#[test]
fn accepts_only_the_current_wsl_guests_unc_mount_source() {
    let source = Path::new("/tmp/memscope/provider.sock");
    assert!(same_mount_source(
        source,
        "/tmp/memscope/provider.sock",
        None
    ));
    for prefix in ["\\\\wsl.localhost\\", "\\\\wsl$\\"] {
        let reported = format!(r"{prefix}kali-linux\tmp\memscope\provider.sock");
        assert!(same_mount_source(source, &reported, Some("kali-linux")));
    }
    assert!(!same_mount_source(
        source,
        r"\\wsl.localhost\ubuntu\tmp\memscope\provider.sock",
        Some("kali-linux")
    ));
    assert!(!same_mount_source(
        source,
        r"\\wsl.localhost\kali-linux\tmp\other\provider.sock",
        Some("kali-linux")
    ));
}

/// Build an isolated fake Docker command that records lifecycle calls.
fn fake_docker(directory: &Path, relay: &Path) -> std::ffi::OsString {
    let log = directory.join("docker.log");
    let inspect = directory.join("inspect.json");
    let allocated = directory.join("allocated");
    let document = serde_json::json!([{
        "Image": IMAGE_ID,
        "Config": {
            "User": "65532:65532",
            "Env": [
                "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "CODEX_HOME=/state",
                "HOME=/state",
                "ALL_PROXY=",
                "HTTP_PROXY=",
                "HTTPS_PROXY=",
                "NO_PROXY=",
                "all_proxy=",
                "http_proxy=",
                "https_proxy=",
                "no_proxy="
            ]
        },
        "HostConfig": {
            "LogConfig": {"Type": "none"},
            "CgroupnsMode": "private",
            "NetworkMode": "none",
            "ReadonlyRootfs": true,
            "Privileged": false,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges:true"],
            "CpuPeriod": 100000,
            "CpuQuota": 100000,
            "Memory": MEMORY_BYTES,
            "MemorySwap": MEMORY_BYTES,
            "PidsLimit": 64,
            "UsernsMode": "",
            "Tmpfs": {"/state": "", "/work": "", "/tmp": ""}
        },
        "Mounts": [{
            "Type": "bind",
            "Source": relay.to_string_lossy(),
            "Destination": RELAY_TARGET,
            "RW": false
        }]
    }]);
    std::fs::write(
        &inspect,
        serde_json::to_vec(&document).expect("encode inspect"),
    )
    .expect("write inspect response");
    let script = format!(
        r#"#!/bin/sh
printf '%s\n' "$1" >> '{}'
case "$1" in
  create)
    while [ -f '{allocated}.pause' ]; do sleep 0.01; done
    : > '{allocated}'
    ;;
  rm) rm -f '{allocated}' ;;
  container) if [ -f '{allocated}' ]; then printf 'allocated\n'; fi ;;
  inspect) cat '{}' ;;
  start)
    while IFS= read -r line; do
      printf '%s\n' '{{"id":1,"result":{{}}}}'
    done
    ;;
esac
"#,
        log.display(),
        inspect.display(),
        allocated = allocated.display()
    );
    let executable = directory.join("docker");
    std::fs::write(&executable, script).expect("write fake Docker executable");
    std::fs::set_permissions(&executable, std::fs::Permissions::from_mode(0o700))
        .expect("make fake Docker executable");
    executable.into_os_string()
}

/// Create the private filesystem shared by a runtime test.
fn test_fixture(label: &str) -> (std::path::PathBuf, std::path::PathBuf, UnixListener) {
    let directory = std::env::temp_dir().join(format!(
        "memscope-analyst-{label}-{}-{}",
        std::process::id(),
        SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .expect("system clock follows UNIX epoch")
            .as_nanos()
    ));
    std::fs::create_dir(&directory).expect("create temporary directory");
    let endpoint = directory.join("relay.sock");
    let listener = UnixListener::bind(&endpoint).expect("bind Unix socket");
    (directory, endpoint, listener)
}

#[tokio::test]
async fn runs_a_bounded_operation_and_removes_its_container() {
    let (directory, endpoint, _listener) = test_fixture("success");
    let docker = fake_docker(&directory, &endpoint);
    let mut runtime = AnalystRuntime::new(IMAGE_ID, Uuid::new_v4()).expect("create runtime");
    runtime.docker = docker;
    let result = runtime
        .run(&endpoint, |client| {
            Box::pin(async move { client.request("test", &Value::Null).await })
        })
        .await
        .expect("complete fake App Server request");
    assert_eq!(result, serde_json::json!({}));
    let log = std::fs::read_to_string(directory.join("docker.log")).expect("read lifecycle calls");
    assert_eq!(
        log.lines().collect::<Vec<_>>(),
        ["create", "inspect", "start", "rm", "container"]
    );
    std::fs::remove_dir_all(directory).expect("remove temporary directory");
}

#[tokio::test]
async fn removes_its_container_when_the_runtime_future_is_cancelled() {
    let (directory, endpoint, _listener) = test_fixture("cancel");
    let docker = fake_docker(&directory, &endpoint);
    let mut runtime = AnalystRuntime::new(IMAGE_ID, Uuid::new_v4()).expect("create runtime");
    runtime.docker = docker;
    let task = tokio::spawn(async move {
        runtime
            .run(&endpoint, |_client| {
                Box::pin(std::future::pending::<Result<(), io::Error>>())
            })
            .await
    });
    let log = directory.join("docker.log");
    tokio::time::timeout(Duration::from_secs(5), async {
        loop {
            if std::fs::read_to_string(&log)
                .is_ok_and(|calls| calls.lines().any(|call| call == "start"))
            {
                break;
            }
            time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await
    .expect("runtime reached the active container");
    task.abort();
    let _ = task.await;
    tokio::time::timeout(Duration::from_secs(5), async {
        loop {
            if std::fs::read_to_string(&log)
                .is_ok_and(|calls| calls.lines().any(|call| call == "container"))
            {
                break;
            }
            time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await
    .expect("cancellation reached container removal verification");
    assert!(!directory.join("allocated").exists());
    std::fs::remove_dir_all(directory).expect("remove temporary directory");
}

#[tokio::test]
async fn waits_for_in_flight_creation_before_cleaning_up_a_cancelled_attempt() {
    let (directory, endpoint, _listener) = test_fixture("cancel-create");
    let docker = fake_docker(&directory, &endpoint);
    let mut runtime = AnalystRuntime::new(IMAGE_ID, Uuid::new_v4()).expect("create runtime");
    runtime.docker = docker;
    let pause = directory.join("allocated.pause");
    std::fs::write(&pause, "").expect("hold container creation");
    let task = tokio::spawn(async move {
        runtime
            .run(&endpoint, |_client| {
                Box::pin(async { Ok::<(), io::Error>(()) })
            })
            .await
    });
    let log = directory.join("docker.log");
    time::timeout(Duration::from_secs(5), async {
        while !log.exists() {
            time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await
    .expect("runtime reached container creation");
    task.abort();
    let _ = task.await;
    std::fs::remove_file(pause).expect("finish container creation");
    let calls = time::timeout(Duration::from_secs(5), async {
        loop {
            let calls = std::fs::read_to_string(&log).expect("read lifecycle calls");
            if calls.lines().any(|call| call == "container") {
                break calls;
            }
            time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await
    .expect("container allocated during cancellation was removed");
    assert_eq!(
        calls.lines().collect::<Vec<_>>(),
        ["create", "inspect", "rm", "container"]
    );
    assert!(!directory.join("allocated").exists());
    std::fs::remove_dir_all(directory).expect("remove temporary directory");
}

#[test]
fn accepts_a_direct_unix_socket_path() {
    let (directory, endpoint, _listener) = test_fixture("relay");
    assert_eq!(
        validate_relay(&endpoint).expect("validate socket"),
        endpoint
    );
    std::fs::remove_dir_all(directory).expect("remove temporary directory");
}
