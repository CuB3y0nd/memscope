//! Bounded payloads for guests that complete one operation over stdio.

use std::io;
use std::path::Path;
use std::time::Duration;

use tokio::io::{AsyncRead, AsyncReadExt, AsyncWriteExt};
use tokio::process::Child;
use tokio::time;

use super::{AnalystRuntime, AnalystRuntimeError, container};

const MAX_OUTPUT: usize = 4 * 1024 * 1024 + 32;
const MAX_DIAGNOSTICS: usize = 16 * 1024;

impl AnalystRuntime {
    /// Run a single Kimi session in the same inspected container as App Server.
    ///
    /// The guest receives only the trusted bootstrap bytes and, for an
    /// investigation, a socket already bound to its exact evidence grant.
    ///
    /// # Errors
    ///
    /// Fails closed on a policy mismatch, invalid relay, oversized result,
    /// missed deadline, unsuccessful guest exit, or failed cleanup.
    pub async fn run_kimi(
        self,
        provider: &Path,
        evidence: Option<&Path>,
        input: Vec<u8>,
        deadline: Duration,
    ) -> Result<Vec<u8>, AnalystRuntimeError> {
        let mut mounts = vec![(
            container::validate_relay(provider)?,
            container::PROVIDER_TARGET,
        )];
        if let Some(path) = evidence {
            mounts.push((container::validate_relay(path)?, container::RELAY_TARGET));
        }
        let profile = container::Profile {
            mounts,
            entrypoint: None,
            home_variable: "KIMI_CODE_HOME",
            diagnostics: true,
        };
        self.launch(profile, move |child| async move {
            time::timeout(deadline, exchange(child, input))
                .await
                .map_err(|_| AnalystRuntimeError::Timeout)?
        })
        .await
    }
}

async fn exchange(mut child: Child, request: Vec<u8>) -> Result<Vec<u8>, AnalystRuntimeError> {
    let mut input = child
        .stdin
        .take()
        .ok_or(AnalystRuntimeError::ContainerExited)?;
    let output = child
        .stdout
        .take()
        .ok_or(AnalystRuntimeError::ContainerExited)?;
    let errors = child
        .stderr
        .take()
        .ok_or(AnalystRuntimeError::ContainerExited)?;
    let ((), bytes, diagnostics) = tokio::try_join!(
        async move {
            input.write_all(&request).await?;
            input.shutdown().await
        },
        async {
            let mut bytes = Vec::new();
            output
                .take(MAX_OUTPUT as u64 + 1)
                .read_to_end(&mut bytes)
                .await?;
            if bytes.len() > MAX_OUTPUT {
                return Err(io::Error::other("Kimi response exceeds the capture limit"));
            }
            Ok(bytes)
        },
        read_diagnostics(errors)
    )
    .map_err(AnalystRuntimeError::Prepare)?;
    let status = child.wait().await.map_err(AnalystRuntimeError::Prepare)?;
    if !status.success() {
        let exit = status
            .code()
            .map_or_else(|| status.to_string(), |code| format!("exit status {code}"));
        return Err(AnalystRuntimeError::ContainerFailed(format!(
            "{exit}; stderr: {}",
            sanitize_diagnostics(&diagnostics)
        )));
    }
    Ok(bytes)
}

async fn read_diagnostics(mut input: impl AsyncRead + Unpin) -> io::Result<Vec<u8>> {
    let mut retained = Vec::new();
    let mut chunk = [0; 2048];
    loop {
        let size = input.read(&mut chunk).await?;
        if size == 0 {
            return Ok(retained);
        }
        retained.extend_from_slice(&chunk[..size]);
        if retained.len() > MAX_DIAGNOSTICS {
            let excess = retained.len() - MAX_DIAGNOSTICS;
            drop(retained.drain(..excess));
        }
    }
}

fn sanitize_diagnostics(bytes: &[u8]) -> String {
    const SENSITIVE: &[&str] = &[
        "authorization",
        "access_token",
        "refresh_token",
        "api_key",
        "api-key",
        "apikey",
        "bearer",
        "credential",
        "cookie",
        "secret",
    ];
    String::from_utf8_lossy(bytes)
        .lines()
        .map(|line| {
            let lower = line.to_lowercase();
            if SENSITIVE.iter().any(|needle| lower.contains(needle)) {
                return "<redacted>".into();
            }
            line.chars()
                .map(|character| {
                    if character == '\t' || !character.is_control() {
                        character
                    } else {
                        ' '
                    }
                })
                .collect()
        })
        .collect::<Vec<String>>()
        .join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn closes_the_input_before_waiting_for_output() {
        let child = tokio::process::Command::new("sh")
            .args(["-c", "cat >/dev/null; printf complete"])
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::piped())
            .kill_on_drop(true)
            .spawn()
            .unwrap();
        let output = time::timeout(
            Duration::from_secs(5),
            exchange(child, b"isolated request".to_vec()),
        )
        .await
        .expect("the guest received EOF")
        .expect("the guest completed");
        assert_eq!(output, b"complete");
    }

    #[tokio::test]
    async fn reports_bounded_redacted_diagnostics_for_a_failed_guest() {
        let child = tokio::process::Command::new("sh")
            .args([
                "-c",
                "printf 'provider refused request\\nAuthorization: Bearer secret-value\\n' >&2; exit 7",
            ])
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::piped())
            .kill_on_drop(true)
            .spawn()
            .unwrap();
        let error = exchange(child, Vec::new())
            .await
            .expect_err("the guest failure must be visible");
        let diagnostic = error.to_string();
        assert!(diagnostic.contains("exit status 7"), "{diagnostic}");
        assert!(
            diagnostic.contains("provider refused request"),
            "{diagnostic}"
        );
        assert!(!diagnostic.contains("secret-value"), "{diagnostic}");
    }
}
