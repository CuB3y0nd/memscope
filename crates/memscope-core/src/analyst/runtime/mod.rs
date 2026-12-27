//! Own a restricted Analyst container for one bounded App Server operation.

mod container;
mod stdio;
#[cfg(test)]
mod tests;

use std::error::Error;
use std::future::Future;
use std::io;
use std::path::{Path, PathBuf};
use std::pin::Pin;
use std::time::Duration;
use tokio::io::AsyncWriteExt;

use thiserror::Error;
use tokio::process::{Child, ChildStdin, ChildStdout};
use tokio::sync::oneshot;
use tokio::time;
use uuid::Uuid;

use super::app_server::{AppServer, AppServerError};

const EXECUTION_TIMEOUT: Duration = Duration::from_secs(180);
const SHUTDOWN_TIMEOUT: Duration = Duration::from_secs(15);
const RPC_TIMEOUT: Duration = Duration::from_secs(20);
const MAX_FRAME: usize = 16 * 1024;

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
    /// The guest exited unsuccessfully with bounded, redacted diagnostics.
    #[error("Analyst container exited before completing the operation: {0}")]
    ContainerFailed(String),
    /// One App Server operation exceeded the client's deadline.
    #[error("Analyst App Server operation failed")]
    AppServer(#[source] AppServerError),
    /// The supplied operation returned an error.
    #[error("Analyst operation failed")]
    Operation(#[source] Box<dyn Error + Send + Sync>),
    /// The complete operation exceeded its runtime budget.
    #[error("Analyst runtime exceeded its execution deadline")]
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

/// Own one App Server operation and its unique Docker container.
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
    subscription: Option<Duration>,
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
            subscription: None,
            image: image.into(),
            name: format!("memscope-analyst-{}", attempt.simple()),
        })
    }

    /// Reserve the only guest socket for provider HTTPS and deliver the login
    /// over private stdin after inspection. Evidence stays on the host until an
    /// admitted tool request arrives. Allow time for setup and interruption.
    #[must_use]
    pub fn with_subscription(mut self, turn_deadline: Duration) -> Self {
        self.subscription =
            Some(turn_deadline.min(Duration::from_secs(900)) + Duration::from_secs(60));
        self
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
        let subscription = self.subscription;
        let profile = container::Profile {
            mounts: vec![(
                container::validate_relay(relay)?,
                if subscription.is_some() {
                    container::PROVIDER_TARGET
                } else {
                    container::RELAY_TARGET
                },
            )],
            entrypoint: subscription.map(|_| include_str!("subscription.sh")),
            home_variable: "CODEX_HOME",
            diagnostics: false,
        };
        self.launch(profile, move |mut attached| async move {
            execute(&mut attached, operation, subscription).await
        })
        .await
    }

    async fn launch<T, F, Fut>(
        self,
        profile: container::Profile,
        operation: F,
    ) -> Result<T, AnalystRuntimeError>
    where
        T: Send + 'static,
        F: FnOnce(Child) -> Fut + Send + 'static,
        Fut: Future<Output = Result<T, AnalystRuntimeError>> + Send,
    {
        let (caller, cancelled) = oneshot::channel();
        let result =
            tokio::spawn(async move { self.run_supervised(&profile, cancelled, operation).await })
                .await
                .map_err(AnalystRuntimeError::Supervision)?;
        drop(caller);
        result
    }

    /// Own the full Docker lifecycle independently of the waiting caller.
    async fn run_supervised<T, F, Fut>(
        self,
        profile: &container::Profile,
        mut cancelled: oneshot::Receiver<()>,
        operation: F,
    ) -> Result<T, AnalystRuntimeError>
    where
        F: FnOnce(Child) -> Fut,
        Fut: Future<Output = Result<T, AnalystRuntimeError>>,
    {
        let result = async {
            container::create(&self.docker, &self.image, &self.name, profile).await?;
            if !container::verify(&self.docker, &self.image, &self.name, profile).await? {
                return Err(AnalystRuntimeError::Isolation);
            }
            if !matches!(
                cancelled.try_recv(),
                Err(oneshot::error::TryRecvError::Empty)
            ) {
                return Err(AnalystRuntimeError::Cancelled);
            }
            let attached = container::attach(&self.docker, &self.name, profile.diagnostics)?;
            tokio::select! {
                biased;
                _ = cancelled => Err(AnalystRuntimeError::Cancelled),
                result = operation(attached) => result,
            }
        }
        .await;
        let removal = container::remove(&self.docker, &self.name).await;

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
    operation: F,
    subscription: Option<Duration>,
) -> Result<T, AnalystRuntimeError>
where
    E: Error + Send + Sync + 'static,
    F: for<'a> FnOnce(&'a mut AppServer<ChildStdout, ChildStdin>) -> AnalystOperation<'a, T, E>,
{
    let mut input = attached
        .stdout
        .take()
        .ok_or(AnalystRuntimeError::ContainerExited)?;
    let mut output = attached
        .stdin
        .take()
        .ok_or(AnalystRuntimeError::ContainerExited)?;
    if subscription.is_some() {
        use tokio::io::AsyncReadExt;
        time::timeout(RPC_TIMEOUT, async {
            send_login(&mut output).await?;
            if input.read_u8().await? != b'R' {
                return Err(io::Error::other("invalid subscription handshake"));
            }
            Ok(())
        })
        .await
        .map_err(|_| AnalystRuntimeError::Timeout)?
        .map_err(AnalystRuntimeError::Prepare)?;
    }
    let frame_limit = if subscription.is_some() {
        512 * 1024
    } else {
        MAX_FRAME
    };
    let mut app_server = AppServer::new(input, output, RPC_TIMEOUT, frame_limit);

    let result = time::timeout(subscription.unwrap_or(EXECUTION_TIMEOUT), async {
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
    .map_err(|_| AnalystRuntimeError::Timeout)??;

    match time::timeout(SHUTDOWN_TIMEOUT, attached.wait()).await {
        Ok(Ok(status)) if status.success() => Ok(result),
        Ok(Ok(_)) | Ok(Err(_)) => Err(AnalystRuntimeError::ContainerExited),
        Err(_) => Err(AnalystRuntimeError::Shutdown),
    }
}

/// Copy the file-based Codex login as opaque bytes. Do not put its contents
/// into configuration, arguments, logs, JSON-RPC, prompts or a host staging file.
async fn send_login(output: &mut ChildStdin) -> io::Result<()> {
    use std::io::Read;
    let home = std::env::var_os("CODEX_HOME")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".codex")))
        .ok_or_else(|| io::Error::other("missing Codex home"))?;
    let login = std::fs::File::open(home.join("auth.json"))?;
    let mut bytes = Vec::new();
    login.take(65537).read_to_end(&mut bytes)?;
    if !(1..=65536).contains(&bytes.len()) {
        return Err(io::Error::other("invalid Codex login file size"));
    }
    output
        .write_all(format!("{}\n", bytes.len()).as_bytes())
        .await?;
    output.write_all(&bytes).await?;
    output.flush().await
}
