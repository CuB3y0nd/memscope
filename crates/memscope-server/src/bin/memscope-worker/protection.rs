//! Publish one deployment's short-lived protection index on an owner-only socket.

use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;

use memscope_core::MemoryProtection;
use memscope_protocol::check::CheckRef;
use serde::Deserialize;
use tokio::io::AsyncWriteExt;
use tokio::net::{UnixListener, UnixStream};
use tokio::sync::{Semaphore, watch};
use tokio::time::{MissedTickBehavior, interval, timeout};

use super::Failure;

/// A launcher-owned socket and the exact sources it is allowed to project.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Request {
    backend_source: String,
    execution_source: String,
    check: CheckRef,
    socket: PathBuf,
}

type Snapshot = Arc<[u8]>;

impl Request {
    /// Start one persistent publisher. The socket accepts no SDK input.
    pub(super) async fn run(self, database: &str) -> Result<(), Failure> {
        let reader = MemoryProtection::open(
            database,
            self.backend_source,
            self.execution_source,
            self.check,
        )?;
        let listener = UnixListener::bind(&self.socket)?;
        fs::set_permissions(&self.socket, fs::Permissions::from_mode(0o600))?;
        let (published, snapshots) = watch::channel(Snapshot::from(&b"null\n"[..]));
        tokio::select! {
            () = publish(reader, published) => Ok(()),
            result = serve(listener, snapshots) => Ok(result?),
        }
    }
}

/// Refresh independently of application traffic. Invalid rows, failures, and
/// oversized indexes publish an explicit unavailable marker.
async fn publish(reader: MemoryProtection, published: watch::Sender<Snapshot>) {
    const MAX_BYTES: usize = 2 * 1024 * 1024;
    let unavailable = Snapshot::from(&b"null\n"[..]);
    let mut ticks = interval(Duration::from_millis(250));
    ticks.set_missed_tick_behavior(MissedTickBehavior::Skip);
    loop {
        ticks.tick().await;
        let snapshot = match timeout(Duration::from_millis(500), reader.refresh()).await {
            Ok(Ok(index)) => match serde_json::to_vec(&index) {
                Ok(mut bytes) if bytes.len() < MAX_BYTES => {
                    bytes.push(b'\n');
                    Snapshot::from(bytes)
                }
                _ => unavailable.clone(),
            },
            _ => unavailable.clone(),
        };
        published.send_replace(snapshot);
    }
}

/// Bound concurrent readers and always share only the latest complete frame.
async fn serve(
    listener: UnixListener,
    snapshots: watch::Receiver<Snapshot>,
) -> std::io::Result<()> {
    let readers = Arc::new(Semaphore::new(16));
    loop {
        let (client, _) = listener.accept().await?;
        if let Ok(permit) = readers.clone().try_acquire_owned() {
            let snapshots = snapshots.clone();
            tokio::spawn(async move {
                let _permit = permit;
                stream(client, snapshots).await;
            });
        }
    }
}

/// Close failed or slow readers. A client's local lease expires without a
/// further valid frame even when it cannot observe the disconnect promptly.
async fn stream(mut client: UnixStream, mut snapshots: watch::Receiver<Snapshot>) {
    loop {
        let snapshot = snapshots.borrow_and_update().clone();
        if !matches!(
            timeout(Duration::from_millis(500), client.write_all(&snapshot)).await,
            Ok(Ok(()))
        ) || snapshots.changed().await.is_err()
        {
            return;
        }
    }
}
