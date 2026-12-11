//! Own a restricted Analyst container for one bounded App Server operation.

use super::app_server::{AppServer, AppServerError};
use serde_json::Value;
use std::{
    error::Error, ffi::OsStr, future::Future, io, os::unix::fs::FileTypeExt, path::Path, pin::Pin,
    process::Stdio, time::Duration,
};
use thiserror::Error;
use tokio::{
    process::{Child, ChildStdin, ChildStdout, Command},
    sync::oneshot,
    time,
};
use uuid::Uuid;

const STARTUP_TIMEOUT: Duration = Duration::from_secs(30);
const EXECUTION_TIMEOUT: Duration = Duration::from_secs(180);
const SHUTDOWN_TIMEOUT: Duration = Duration::from_secs(15);
const RPC_TIMEOUT: Duration = Duration::from_secs(20);
const MAX_FRAME: usize = 16 * 1024;
const MEMORY_BYTES: u64 = 512 * 1024 * 1024;
const RELAY_TARGET: &str = "/run/memscope/journal.sock";

/// A future that uses one isolated App Server connection.
pub type AnalystOperation<'a, T, E> = Pin<Box<dyn Future<Output = Result<T, E>> + Send + 'a>>;

/// Failure to start, use, or clean up an isolated Analyst runtime.
#[derive(Debug, Error)]
pub enum AnalystRuntimeError {
    /// The approved Journal relay is not a usable Unix socket path.
    #[error("invalid Analyst Journal relay")]
    Relay(#[source] io::Error),
    /// The configured local image is not an immutable Docker image ID.
    #[error("expected an immutable local Analyst image ID")]
    Image,
    /// Docker could not create or inspect the isolated container.
    #[error("could not prepare the Analyst container")]
    Prepare(#[source] io::Error),
    /// The created container did not match the required Docker configuration.
    #[error("Analyst container configuration did not satisfy the isolation profile")]
    Isolation,
    /// The container or attached Docker command exited before the operation completed.
    #[error("Analyst container exited before completing the operation")]
    ContainerExited,
    /// One App Server operation exceeded the client's deadline.
    #[error("Analyst App Server operation failed")]
    AppServer(#[source] AppServerError),
    /// The supplied operation returned an error.
    #[error("Analyst operation failed")]
    Operation(#[source] Box<dyn Error + Send + Sync>),
    /// The complete operation exceeded its runtime budget.
    #[error("Analyst runtime exceeded its 180-second limit")]
    Timeout,
    /// The caller cancelled the operation.
    #[error("Analyst runtime operation cancelled")]
    Cancelled,
    /// The task supervising the runtime stopped unexpectedly.
    #[error("Analyst runtime supervision failed")]
    Supervision(#[source] tokio::task::JoinError),
    /// The container did not stop within the shutdown grace period.
    #[error("Analyst container did not stop within its shutdown grace period")]
    Shutdown,
    /// Container removal failed after a successful operation.
    #[error("could not remove the Analyst container")]
    Removal(#[source] io::Error),
    /// Runtime execution failed and container cleanup also failed.
    #[error("Analyst runtime failed and container cleanup also failed")]
    Cleanup {
        /// The original runtime failure.
        #[source]
        cause: Box<Self>,
        /// The failed Docker cleanup operation.
        cleanup: io::Error,
    },
}

/// Own one offline App Server operation and its unique Docker container.
///
/// The image ID identifies a locally built, approved image. Docker never pulls
/// at runtime. The container starts only after its configuration is inspected.
/// A supervisor owns preparation and cleanup so cancelling the caller cannot
/// interrupt either step while the Tokio runtime is still running.
#[derive(Debug)]
pub struct AnalystRuntime {
    docker: std::ffi::OsString,
    image: String,
    name: String,
}

impl AnalystRuntime {
    /// Prepare the runtime with an immutable local image ID and unique attempt ID.
    ///
    /// The attempt ID determines the container name so a launcher can recover
    /// this specific container after an unexpected driver process exit.
    ///
    /// # Errors
    ///
    /// Rejects image tags and malformed Docker image IDs.
    pub fn new(image: &str, attempt: Uuid) -> Result<Self, AnalystRuntimeError> {
        if !image.strip_prefix("sha256:").is_some_and(|digest| {
            digest.len() == 64
                && digest
                    .bytes()
                    .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
        }) {
            return Err(AnalystRuntimeError::Image);
        }
        Ok(Self {
            docker: "docker".into(),
            image: image.into(),
            name: format!("memscope-analyst-{}", attempt.simple()),
        })
    }

    /// Run one operation through an isolated App Server and verify container removal.
    ///
    /// The operation deadline begins after Docker prepares the container.
    /// Dropping the caller cancels App Server work and leaves cleanup to the
    /// supervisor. A process exit requires the launcher to recover by attempt ID.
    ///
    /// # Errors
    ///
    /// Returns an error if the relay is invalid, Docker setup or isolation checks
    /// fail, the operation or App Server fails, a deadline expires, or cleanup fails.
    pub async fn run<T, E, F>(self, relay: &Path, operation: F) -> Result<T, AnalystRuntimeError>
    where
        T: Send + 'static,
        E: Error + Send + Sync + 'static,
        F: for<'a> FnOnce(&'a mut AppServer<ChildStdout, ChildStdin>) -> AnalystOperation<'a, T, E>
            + Send
            + 'static,
    {
        let relay = validate_relay(relay)?;
        let (caller, cancelled) = oneshot::channel();
        let result =
            tokio::spawn(async move { self.run_supervised(&relay, cancelled, operation).await })
                .await
                .map_err(AnalystRuntimeError::Supervision)?;
        drop(caller);
        result
    }

    /// Own the full Docker lifecycle independently of the waiting caller.
    async fn run_supervised<T, E, F>(
        self,
        relay: &Path,
        mut cancelled: oneshot::Receiver<()>,
        operation: F,
    ) -> Result<T, AnalystRuntimeError>
    where
        E: Error + Send + Sync + 'static,
        F: for<'a> FnOnce(&'a mut AppServer<ChildStdout, ChildStdin>) -> AnalystOperation<'a, T, E>,
    {
        let result = async {
            create_container(&self.docker, &self.image, &self.name, relay).await?;
            if !inspect_isolated_container(&self.docker, &self.image, &self.name, relay).await? {
                return Err(AnalystRuntimeError::Isolation);
            }
            if !matches!(
                cancelled.try_recv(),
                Err(oneshot::error::TryRecvError::Empty)
            ) {
                return Err(AnalystRuntimeError::Cancelled);
            }
            let mut attached = attach(&self.docker, &self.name)?;
            execute(&mut attached, cancelled, operation).await
        }
        .await;
        let removal = remove_container(&self.docker, &self.name).await;

        match (result, removal) {
            (Ok(value), Ok(())) => Ok(value),
            (Err(cause), Ok(())) => Err(cause),
            (Ok(_), Err(cleanup)) => Err(AnalystRuntimeError::Removal(cleanup)),
            (Err(cause), Err(cleanup)) => Err(AnalystRuntimeError::Cleanup {
                cause: Box::new(cause),
                cleanup,
            }),
        }
    }
}

/// Attach stdio, bound App Server work, and require a clean exit for success.
async fn execute<T, E, F>(
    attached: &mut Child,
    cancelled: oneshot::Receiver<()>,
    operation: F,
) -> Result<T, AnalystRuntimeError>
where
    E: Error + Send + Sync + 'static,
    F: for<'a> FnOnce(&'a mut AppServer<ChildStdout, ChildStdin>) -> AnalystOperation<'a, T, E>,
{
    let input = attached
        .stdout
        .take()
        .ok_or(AnalystRuntimeError::ContainerExited)?;
    let output = attached
        .stdin
        .take()
        .ok_or(AnalystRuntimeError::ContainerExited)?;
    let mut app_server = AppServer::new(input, output, RPC_TIMEOUT, MAX_FRAME);

    let result = tokio::select! {
        biased;
        _ = cancelled => return Err(AnalystRuntimeError::Cancelled),
        result = time::timeout(EXECUTION_TIMEOUT, async {
            let result = operation(&mut app_server)
                .await
                .map_err(|error| AnalystRuntimeError::Operation(Box::new(error)))?;
            app_server
                .finish()
                .await
                .map_err(AnalystRuntimeError::AppServer)?;
            Ok::<T, AnalystRuntimeError>(result)
        }) => result.map_err(|_| AnalystRuntimeError::Timeout)??,
    };

    match time::timeout(SHUTDOWN_TIMEOUT, attached.wait()).await {
        Ok(Ok(status)) if status.success() => Ok(result),
        Ok(Ok(_)) | Ok(Err(_)) => Err(AnalystRuntimeError::ContainerExited),
        Err(_) => Err(AnalystRuntimeError::Shutdown),
    }
}

/// Resolve a caller-approved relay path without accepting symlink substitution.
fn validate_relay(path: &Path) -> Result<std::path::PathBuf, AnalystRuntimeError> {
    let metadata = std::fs::symlink_metadata(path).map_err(AnalystRuntimeError::Relay)?;
    if !metadata.file_type().is_socket() {
        return Err(AnalystRuntimeError::Relay(io::Error::new(
            io::ErrorKind::InvalidInput,
            "relay path is not a Unix socket",
        )));
    }
    let path = path.canonicalize().map_err(AnalystRuntimeError::Relay)?;
    if path.to_string_lossy().contains(',') {
        return Err(AnalystRuntimeError::Relay(io::Error::new(
            io::ErrorKind::InvalidInput,
            "relay path cannot contain a Docker mount separator",
        )));
    }
    Ok(path)
}

/// Create a named container with explicit runtime restrictions and no host environment inheritance.
async fn create_container(
    docker: &OsStr,
    image: &str,
    name: &str,
    relay: &Path,
) -> Result<(), AnalystRuntimeError> {
    let mount = format!(
        "type=bind,source={},target={RELAY_TARGET},readonly",
        relay.display()
    );
    let mut command = Command::new(docker);
    command
        .args([
            OsStr::new("create"),
            OsStr::new("--pull"),
            OsStr::new("never"),
            OsStr::new("--name"),
            OsStr::new(name),
            OsStr::new("--label"),
            OsStr::new("io.memscope.analyst.runtime=true"),
            OsStr::new("--log-driver"),
            OsStr::new("none"),
            OsStr::new("--cgroupns"),
            OsStr::new("private"),
            OsStr::new("--interactive"),
            OsStr::new("--network"),
            OsStr::new("none"),
            OsStr::new("--read-only"),
            OsStr::new("--user"),
            OsStr::new("65532:65532"),
            OsStr::new("--cap-drop"),
            OsStr::new("ALL"),
            OsStr::new("--security-opt"),
            OsStr::new("no-new-privileges:true"),
            OsStr::new("--cpu-period"),
            OsStr::new("100000"),
            OsStr::new("--cpu-quota"),
            OsStr::new("100000"),
            OsStr::new("--memory"),
            OsStr::new("512m"),
            OsStr::new("--memory-swap"),
            OsStr::new("512m"),
            OsStr::new("--pids-limit"),
            OsStr::new("64"),
            OsStr::new("--tmpfs"),
            OsStr::new("/state:uid=65532,gid=65532,mode=0700,nosuid,nodev,noexec,size=33554432"),
            OsStr::new("--tmpfs"),
            OsStr::new("/work:uid=65532,gid=65532,mode=0700,nosuid,nodev,noexec,size=16777216"),
            OsStr::new("--tmpfs"),
            OsStr::new("/tmp:uid=65532,gid=65532,mode=0700,nosuid,nodev,noexec,size=16777216"),
        ])
        .arg("--mount")
        .arg(mount)
        .args([
            "--env=ALL_PROXY=",
            "--env=HTTP_PROXY=",
            "--env=HTTPS_PROXY=",
            "--env=NO_PROXY=",
            "--env=all_proxy=",
            "--env=http_proxy=",
            "--env=https_proxy=",
            "--env=no_proxy=",
            image,
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .kill_on_drop(true);
    let output = run_bounded(&mut command, STARTUP_TIMEOUT)
        .await
        .map_err(AnalystRuntimeError::Prepare)?;
    if output.status.success() {
        Ok(())
    } else {
        Err(AnalystRuntimeError::Prepare(io::Error::other(
            "Docker did not create the Analyst container",
        )))
    }
}

/// Inspect daemon-applied settings before any Analyst process can start.
async fn inspect_isolated_container(
    docker: &OsStr,
    image: &str,
    name: &str,
    relay: &Path,
) -> Result<bool, AnalystRuntimeError> {
    let mut command = Command::new(docker);
    command
        .args(["inspect", name])
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .kill_on_drop(true);
    let output = run_bounded(&mut command, STARTUP_TIMEOUT)
        .await
        .map_err(AnalystRuntimeError::Prepare)?;
    if !output.status.success() {
        return Err(AnalystRuntimeError::Prepare(io::Error::other(
            "Docker could not inspect the Analyst container",
        )));
    }
    let document: Vec<Value> = serde_json::from_slice(&output.stdout).map_err(|error| {
        AnalystRuntimeError::Prepare(io::Error::new(io::ErrorKind::InvalidData, error))
    })?;
    let Some(container) = document.first() else {
        return Ok(false);
    };
    let host = &container["HostConfig"];
    let config = &container["Config"];
    let mounts = container["Mounts"].as_array();
    let only_relay_mounted = mounts.is_some_and(|mounts| {
        let [mount] = mounts.as_slice() else {
            return false;
        };
        mount["Type"] == "bind"
            && mount["Source"] == relay.to_string_lossy().as_ref()
            && mount["Destination"] == RELAY_TARGET
            && mount["RW"] == false
    });
    let environment_is_restricted = config["Env"].as_array().is_some_and(|environment| {
        environment.iter().all(|entry| {
            let Some(entry) = entry.as_str() else {
                return false;
            };
            matches!(
                entry.split_once('='),
                Some(("PATH" | "HOME" | "CODEX_HOME" | "HOSTNAME", _))
                    | Some((
                        "ALL_PROXY"
                            | "HTTP_PROXY"
                            | "HTTPS_PROXY"
                            | "NO_PROXY"
                            | "all_proxy"
                            | "http_proxy"
                            | "https_proxy"
                            | "no_proxy",
                        "",
                    ))
            )
        })
    });
    let tmpfs = &host["Tmpfs"];
    Ok(container["Image"] == image
        && config["User"] == "65532:65532"
        && host["LogConfig"]["Type"] == "none"
        && host["CgroupnsMode"] == "private"
        && host["NetworkMode"] == "none"
        && host["ReadonlyRootfs"] == true
        && host["CapDrop"]
            .as_array()
            .is_some_and(|caps| caps.iter().any(|cap| cap == "ALL"))
        && host["SecurityOpt"].as_array().is_some_and(|options| {
            options
                .iter()
                .any(|option| option == "no-new-privileges:true")
        })
        && host["CpuPeriod"] == 100_000
        && host["CpuQuota"] == 100_000
        && host["Memory"] == MEMORY_BYTES
        && host["MemorySwap"] == MEMORY_BYTES
        && host["PidsLimit"] == 64
        && host["UsernsMode"].as_str().unwrap_or("").is_empty()
        && tmpfs["/state"].is_string()
        && tmpfs["/work"].is_string()
        && tmpfs["/tmp"].is_string()
        && only_relay_mounted
        && environment_is_restricted)
}

/// Attach to the already-created container while preserving separate App Server stdout.
fn attach(docker: &OsStr, name: &str) -> Result<Child, AnalystRuntimeError> {
    let mut command = Command::new(docker);
    command
        .args(["start", "--attach", "--interactive", name])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .kill_on_drop(true);
    command.spawn().map_err(AnalystRuntimeError::Prepare)
}

/// Run one Docker client command within a fixed setup deadline.
async fn run_bounded(
    command: &mut Command,
    limit: Duration,
) -> Result<std::process::Output, io::Error> {
    time::timeout(limit, command.output())
        .await
        .map_err(|_| io::Error::new(io::ErrorKind::TimedOut, "Docker command timed out"))?
}

/// Force-remove this attempt and verify absence using an exact container name.
async fn remove_container(docker: &OsStr, name: &str) -> Result<(), io::Error> {
    let deadline = time::Instant::now() + SHUTDOWN_TIMEOUT;
    let mut remove = Command::new(docker);
    remove
        .args(["rm", "--force", name])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .kill_on_drop(true);
    // Docker may report an absent container if preparation failed before creation.
    let _ = run_bounded(
        &mut remove,
        deadline.saturating_duration_since(time::Instant::now()),
    )
    .await;

    let mut list = Command::new(docker);
    list.args(["container", "ls", "--all", "--quiet", "--filter"])
        .arg(format!("name=^/{name}$"))
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .kill_on_drop(true);
    let result = run_bounded(
        &mut list,
        deadline.saturating_duration_since(time::Instant::now()),
    )
    .await?;
    if result.status.success() && result.stdout.is_empty() {
        Ok(())
    } else {
        Err(io::Error::other(
            "Docker could not verify Analyst container removal",
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        os::unix::{fs::PermissionsExt, net::UnixListener},
        time::SystemTime,
    };

    const IMAGE_ID: &str =
        "sha256:0000000000000000000000000000000000000000000000000000000000000000";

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
        let log =
            std::fs::read_to_string(directory.join("docker.log")).expect("read lifecycle calls");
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
    fn accepts_only_a_direct_unix_socket_path() {
        let directory = std::env::temp_dir().join(format!(
            "memscope-analyst-relay-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(SystemTime::UNIX_EPOCH)
                .expect("system clock follows UNIX epoch")
                .as_nanos()
        ));
        std::fs::create_dir(&directory).expect("create temporary directory");
        let endpoint = directory.join("relay.sock");
        let _listener = UnixListener::bind(&endpoint).expect("bind Unix socket");
        assert_eq!(
            validate_relay(&endpoint).expect("validate socket"),
            endpoint
        );
        assert!(matches!(
            validate_relay(&directory),
            Err(AnalystRuntimeError::Relay(_))
        ));
        std::fs::remove_dir_all(directory).expect("remove temporary directory");
    }

    #[test]
    fn rejects_a_symlink_instead_of_mounting_its_target() {
        let directory = std::env::temp_dir().join(format!(
            "memscope-analyst-symlink-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(SystemTime::UNIX_EPOCH)
                .expect("system clock follows UNIX epoch")
                .as_nanos()
        ));
        std::fs::create_dir(&directory).expect("create temporary directory");
        let endpoint = directory.join("relay.sock");
        let _listener = UnixListener::bind(&endpoint).expect("bind Unix socket");
        let alias = directory.join("alias.sock");
        std::os::unix::fs::symlink(&endpoint, &alias).expect("create socket alias");
        assert!(matches!(
            validate_relay(&alias),
            Err(AnalystRuntimeError::Relay(_))
        ));
        std::fs::remove_dir_all(directory).expect("remove temporary directory");
    }
}
