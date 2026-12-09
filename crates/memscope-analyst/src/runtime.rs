//! Own a restricted Analyst container for one bounded App Server operation.

use crate::{AppServer, AppServerError};
use serde_json::Value;
use std::{
    error::Error, ffi::OsStr, future::Future, io, os::unix::fs::FileTypeExt, path::Path, pin::Pin,
    process::Stdio, time::Duration,
};
use thiserror::Error;
use tokio::{
    process::{Child, ChildStdin, ChildStdout, Command},
    time,
};
use uuid::Uuid;

const IMAGE: &str = "memscope-local/analyst:codex-0.174.0";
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

/// Start the pinned offline Analyst image and own its complete lifecycle.
///
/// One invocation receives one read-only Unix socket mount. Docker configuration
/// is inspected before the container starts, then the image entrypoint checks
/// effective isolation controls before launching App Server. The operation and
/// clean App Server shutdown share a 180-second deadline. Dropping the future
/// schedules container removal, and every returned result waits for cleanup.
#[derive(Debug)]
pub struct AnalystRuntime {
    docker: std::ffi::OsString,
}

impl Default for AnalystRuntime {
    fn default() -> Self {
        Self {
            docker: "docker".into(),
        }
    }
}

impl AnalystRuntime {
    /// Run one operation through an isolated App Server connected to an approved relay.
    ///
    /// # Errors
    ///
    /// Returns an error if the relay is invalid, Docker setup or isolation checks
    /// fail, the operation or App Server fails, a deadline expires, or cleanup fails.
    pub async fn run<T, E, F>(&self, relay: &Path, operation: F) -> Result<T, AnalystRuntimeError>
    where
        T: Send,
        E: Error + Send + Sync + 'static,
        F: for<'a> FnOnce(&'a mut AppServer<ChildStdout, ChildStdin>) -> AnalystOperation<'a, T, E>
            + Send,
    {
        let relay = validate_relay(relay)?;
        let name = format!("memscope-analyst-{}", Uuid::new_v4().simple());
        let mut cleanup = ContainerCleanup::new(name.clone(), self.docker.clone());
        let prepared = async {
            create_container(&self.docker, &name, &relay).await?;
            if !inspect_isolated_container(&self.docker, &name, &relay).await? {
                return Err(AnalystRuntimeError::Isolation);
            }
            attach(&self.docker, &name)
        }
        .await;
        let mut attached = match prepared {
            Ok(attached) => attached,
            Err(cause) => {
                let removal = remove_container(&self.docker, &name).await;
                if removal.is_ok() {
                    cleanup.disarm();
                }
                return match removal {
                    Ok(()) => Err(cause),
                    Err(cleanup) => Err(AnalystRuntimeError::Cleanup {
                        cause: Box::new(cause),
                        cleanup,
                    }),
                };
            }
        };
        let input = attached
            .stdout
            .take()
            .ok_or(AnalystRuntimeError::ContainerExited)?;
        let output = attached
            .stdin
            .take()
            .ok_or(AnalystRuntimeError::ContainerExited)?;
        let mut app_server = AppServer::new(input, output, RPC_TIMEOUT, MAX_FRAME);

        let execution = time::timeout(EXECUTION_TIMEOUT, async {
            let result = operation(&mut app_server)
                .await
                .map_err(|error| AnalystRuntimeError::Operation(Box::new(error)))?;
            app_server
                .finish()
                .await
                .map_err(AnalystRuntimeError::AppServer)?;
            Ok::<T, AnalystRuntimeError>(result)
        })
        .await
        .unwrap_or(Err(AnalystRuntimeError::Timeout));

        let result = match execution {
            Ok(value) => match time::timeout(SHUTDOWN_TIMEOUT, attached.wait()).await {
                Ok(Ok(status)) if status.success() => Ok(value),
                Ok(Ok(_)) | Ok(Err(_)) => Err(AnalystRuntimeError::ContainerExited),
                Err(_) => Err(AnalystRuntimeError::Shutdown),
            },
            Err(error) => Err(error),
        };

        let removal = remove_container(&self.docker, &name).await;
        if removal.is_ok() {
            cleanup.disarm();
        }
        if result.is_err() || removal.is_err() {
            stop_attached(&mut attached).await;
        }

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
            OsStr::new("--name"),
            OsStr::new(name),
            OsStr::new("--label"),
            OsStr::new("io.memscope.analyst.runtime=true"),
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
            IMAGE,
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
    Ok(config["User"] == "65532:65532"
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
        .stderr(Stdio::inherit())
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

/// Remove the uniquely named container within the cleanup deadline.
async fn remove_container(docker: &OsStr, name: &str) -> Result<(), io::Error> {
    let mut command = Command::new(docker);
    command
        .args(["rm", "--force", name])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .kill_on_drop(true);
    let output = run_bounded(&mut command, SHUTDOWN_TIMEOUT).await?;
    if output.status.success() {
        Ok(())
    } else {
        Err(io::Error::other(
            "Docker did not remove the Analyst container",
        ))
    }
}

/// Reap the Docker attach client after its owned container has stopped.
async fn stop_attached(attached: &mut Child) {
    if time::timeout(SHUTDOWN_TIMEOUT, attached.wait())
        .await
        .is_err()
    {
        let _ = attached.kill().await;
        let _ = attached.wait().await;
    }
}

/// Retry cleanup when a caller cancels the runtime future.
struct ContainerCleanup {
    name: String,
    docker: std::ffi::OsString,
    armed: bool,
}

impl ContainerCleanup {
    /// Track a container before its first asynchronous Docker operation.
    fn new(name: String, docker: std::ffi::OsString) -> Self {
        Self {
            name,
            docker,
            armed: true,
        }
    }

    /// Disarm after awaited cleanup succeeds.
    fn disarm(&mut self) {
        self.armed = false;
    }
}

impl Drop for ContainerCleanup {
    fn drop(&mut self) {
        if !self.armed {
            return;
        }
        let name = self.name.clone();
        let fallback_name = name.clone();
        let docker = self.docker.clone();
        let fallback_docker = docker.clone();
        if std::thread::Builder::new()
            .name("memscope-analyst-cleanup".into())
            .spawn(move || {
                let _ = std::process::Command::new(&docker)
                    .args(["rm", "--force", &name])
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .status();
            })
            .is_err()
        {
            let _ = std::process::Command::new(fallback_docker)
                .args(["rm", "--force", &fallback_name])
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        os::unix::{fs::PermissionsExt, net::UnixListener},
        time::SystemTime,
    };

    /// Build an isolated fake Docker command that records lifecycle calls.
    fn fake_docker(directory: &Path, relay: &Path) -> std::ffi::OsString {
        let log = directory.join("docker.log");
        let inspect = directory.join("inspect.json");
        let document = serde_json::json!([{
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
  inspect) cat '{}' ;;
  start)
    while IFS= read -r line; do
      printf '%s\n' '{{"id":1,"result":{{}}}}'
    done
    ;;
esac
"#,
            log.display(),
            inspect.display()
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
        let runtime = AnalystRuntime { docker };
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
            ["create", "inspect", "start", "rm"]
        );
        std::fs::remove_dir_all(directory).expect("remove temporary directory");
    }

    #[tokio::test]
    async fn removes_its_container_when_the_runtime_future_is_cancelled() {
        let (directory, endpoint, _listener) = test_fixture("cancel");
        let docker = fake_docker(&directory, &endpoint);
        let runtime = AnalystRuntime { docker };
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
                    .is_ok_and(|calls| calls.lines().any(|call| call == "rm"))
                {
                    break;
                }
                time::sleep(Duration::from_millis(10)).await;
            }
        })
        .await
        .expect("cancellation scheduled container removal");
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
