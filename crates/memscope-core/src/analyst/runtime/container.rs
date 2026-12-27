//! Docker restrictions and lifecycle primitives for a single isolated Analyst.
//!
//! Inspect the effective configuration before connecting the RPC stream.
//! Cleanup is complete only after a second lookup confirms container absence.

use std::ffi::OsStr;
use std::io;
use std::os::unix::fs::FileTypeExt;
use std::path::Path;
use std::process::Stdio;
use std::time::Duration;

use serde_json::Value;
use tokio::process::{Child, Command};
use tokio::time;

use super::{AnalystRuntimeError, SHUTDOWN_TIMEOUT};

const STARTUP_TIMEOUT: Duration = Duration::from_secs(30);
pub(super) const MEMORY_BYTES: u64 = 512 * 1024 * 1024;
pub(super) const RELAY_TARGET: &str = "/run/memscope/journal.sock";

pub(super) const PROVIDER_TARGET: &str = "/run/memscope/provider.sock";

/// The trusted caller selects exactly the sockets and startup script for this guest.
pub(super) struct Profile {
    pub mounts: Vec<(std::path::PathBuf, &'static str)>,
    pub entrypoint: Option<&'static str>,
    pub home_variable: &'static str,
    pub diagnostics: bool,
}

/// Resolve a caller-approved relay path without accepting symlink substitution.
pub(super) fn validate_relay(path: &Path) -> Result<std::path::PathBuf, AnalystRuntimeError> {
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

/// Match a Linux bind source with Docker Desktop's UNC spelling for this WSL guest.
pub(super) fn same_mount_source(source: &Path, reported: &str, distro: Option<&str>) -> bool {
    let expected = source.to_string_lossy();
    if reported == expected {
        return true;
    }
    let Some(distro) = distro.filter(|name| !name.is_empty()) else {
        return false;
    };
    let path = expected.replace('/', "\\");
    reported == format!("\\\\wsl.localhost\\{distro}{path}")
        || reported == format!("\\\\wsl$\\{distro}{path}")
}

/// Create a named container with explicit runtime restrictions and no host environment inheritance.
pub(super) async fn create(
    docker: &OsStr,
    image: &str,
    name: &str,
    profile: &Profile,
) -> Result<(), AnalystRuntimeError> {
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
        .args([
            "--env=ALL_PROXY=",
            "--env=HTTP_PROXY=",
            "--env=HTTPS_PROXY=",
            "--env=NO_PROXY=",
            "--env=all_proxy=",
            "--env=http_proxy=",
            "--env=https_proxy=",
            "--env=no_proxy=",
        ]);
    for (source, target) in &profile.mounts {
        command.arg("--mount").arg(format!(
            "type=bind,source={},target={target},readonly",
            source.display()
        ));
    }
    if let Some(script) = profile.entrypoint {
        command.args(["--entrypoint", "/bin/sh", image, "-c", script]);
    } else {
        command.arg(image);
    }
    command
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
pub(super) async fn verify(
    docker: &OsStr,
    image: &str,
    name: &str,
    profile: &Profile,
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
    let distro = std::env::var("WSL_DISTRO_NAME").ok();
    let only_expected_mounts = mounts.is_some_and(|mounts| {
        let bound = |source: &Path, target: &str| {
            mounts.iter().any(|mount| {
                mount["Type"] == "bind"
                    && mount["Source"].as_str().is_some_and(|reported| {
                        same_mount_source(source, reported, distro.as_deref())
                    })
                    && mount["Destination"] == target
                    && mount["RW"] == false
            })
        };
        mounts.len() == profile.mounts.len()
            && profile
                .mounts
                .iter()
                .all(|(source, target)| bound(source, target))
    });
    let entrypoint_is_restricted = profile.entrypoint.is_none_or(|script| {
        config["Entrypoint"] == serde_json::json!(["/bin/sh"])
            && config["Cmd"] == serde_json::json!(["-c", script])
    });
    let environment_is_restricted = config["Env"].as_array().is_some_and(|environment| {
        environment.iter().all(|entry| {
            let Some(entry) = entry.as_str() else {
                return false;
            };
            entry == format!("{}=/state", profile.home_variable)
                || matches!(
                    entry.split_once('='),
                    Some(("PATH" | "HOSTNAME", _))
                        | Some(("HOME", "/state"))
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
    let required = [
        ("image", container["Image"] == image),
        ("user", config["User"] == "65532:65532"),
        ("log_driver", host["LogConfig"]["Type"] == "none"),
        ("cgroupns", host["CgroupnsMode"] == "private"),
        ("network", host["NetworkMode"] == "none"),
        ("read_only", host["ReadonlyRootfs"] == true),
        ("privileged", host["Privileged"] == false),
        (
            "capabilities",
            host["CapDrop"]
                .as_array()
                .is_some_and(|caps| caps.iter().any(|cap| cap == "ALL")),
        ),
        (
            "security_options",
            host["SecurityOpt"].as_array().is_some_and(|options| {
                options
                    .iter()
                    .any(|option| option == "no-new-privileges:true")
            }),
        ),
        ("cpu_period", host["CpuPeriod"] == 100_000),
        ("cpu_quota", host["CpuQuota"] == 100_000),
        ("memory", host["Memory"] == MEMORY_BYTES),
        ("memory_swap", host["MemorySwap"] == MEMORY_BYTES),
        ("pids_limit", host["PidsLimit"] == 64),
        (
            "user_namespace",
            host["UsernsMode"].as_str().unwrap_or("").is_empty(),
        ),
        ("state_tmpfs", tmpfs["/state"].is_string()),
        ("work_tmpfs", tmpfs["/work"].is_string()),
        ("tmp_tmpfs", tmpfs["/tmp"].is_string()),
        ("entrypoint", entrypoint_is_restricted),
        ("mounts", only_expected_mounts),
        ("environment", environment_is_restricted),
    ];
    let mismatches = required
        .iter()
        .filter_map(|(name, valid)| (!valid).then_some(*name))
        .collect::<Vec<_>>();
    if !mismatches.is_empty() {
        eprintln!("Analyst isolation mismatch: {}", mismatches.join(", "));
    }
    Ok(mismatches.is_empty())
}

/// Attach to the already-created container while preserving separate App Server stdout.
pub(super) fn attach(
    docker: &OsStr,
    name: &str,
    diagnostics: bool,
) -> Result<Child, AnalystRuntimeError> {
    let mut command = Command::new(docker);
    command
        .args(["start", "--attach", "--interactive", name])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(if diagnostics {
            Stdio::piped()
        } else {
            Stdio::null()
        })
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
pub(super) async fn remove(docker: &OsStr, name: &str) -> Result<(), io::Error> {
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
