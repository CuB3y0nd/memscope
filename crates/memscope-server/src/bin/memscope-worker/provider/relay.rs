//! Only the account provider is reachable through the guest socket.

use std::fs::{self, DirBuilder, Permissions};
use std::io;
use std::net::SocketAddr;
use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
use std::path::PathBuf;
use std::time::Duration;

use tokio::io::{AsyncRead, AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpStream, UnixListener, UnixStream};
use tokio::task::JoinSet;
use tokio::time::timeout;
use uuid::Uuid;

/// Keep the socket under an owner-only directory. Rootless Docker
/// translates the guest UID, so the socket itself must admit that UID.
pub(super) struct ProviderRelay {
    directory: PathBuf,
    pub(super) provider: PathBuf,
    tasks: JoinSet<io::Result<()>>,
}

impl ProviderRelay {
    /// Start one disposable listener for the isolated account session.
    pub(super) fn open() -> io::Result<Self> {
        let directory = std::env::temp_dir().join(format!("memscope-{}", Uuid::new_v4()));
        DirBuilder::new().mode(0o700).create(&directory)?;
        let mut relay = Self {
            provider: directory.join("provider.sock"),
            directory,
            tasks: JoinSet::new(),
        };
        let provider = UnixListener::bind(&relay.provider)?;
        fs::set_permissions(&relay.provider, Permissions::from_mode(0o666))?;
        relay.tasks.spawn(listen(provider, local_proxy()?));
        Ok(relay)
    }
}

impl Drop for ProviderRelay {
    fn drop(&mut self) {
        self.tasks.abort_all();
        let _ = fs::remove_file(&self.provider);
        let _ = fs::remove_dir(&self.directory);
    }
}

/// Only the host's explicit loopback HTTP proxy may relay provider TLS.
/// Never send login data, credentials or guest-supplied headers to a proxy.
fn local_proxy() -> io::Result<Option<SocketAddr>> {
    let Some(proxy) = std::env::var("HTTPS_PROXY")
        .ok()
        .or_else(|| std::env::var("https_proxy").ok())
        .filter(|v| !v.is_empty())
    else {
        return Ok(None);
    };
    proxy
        .strip_prefix("http://")
        .and_then(|value| value.trim_end_matches('/').parse::<SocketAddr>().ok())
        .filter(|addr| addr.ip().is_loopback())
        .map(Some)
        .ok_or_else(|| io::Error::other("expected a local HTTP CONNECT proxy"))
}

/// Cap simultaneous provider connections independently of turn length.
async fn listen(listener: UnixListener, proxy: Option<SocketAddr>) -> io::Result<()> {
    let mut connections = JoinSet::new();
    loop {
        tokio::select! {
            Some(_) = connections.join_next(), if !connections.is_empty() => {},
            connection = listener.accept(), if connections.len() < 8 => {
                let (stream, _) = connection?;
                connections.spawn(tunnel(stream,proxy));
            }
        }
    }
}

/// Read exactly through the end of the handshake. Do not consume any
/// TLS application data or accept overlong unterminated proxy requests.
async fn header(input: &mut (impl AsyncRead + Unpin)) -> io::Result<Vec<u8>> {
    let mut bytes = Vec::new();
    while bytes.len() < 4096 {
        bytes.push(input.read_u8().await?);
        if bytes.ends_with(b"\r\n\r\n") {
            return Ok(bytes);
        }
    }
    Err(io::Error::other("oversized CONNECT header"))
}

/// Never derive an outbound host or port from the container's request.
async fn tunnel(mut client: UnixStream, proxy: Option<SocketAddr>) -> io::Result<()> {
    let mut provider = timeout(Duration::from_secs(12), async {
        let request = header(&mut client).await?;
        if !request.starts_with(b"CONNECT chatgpt.com:443 HTTP/1.1\r\n") {
            client.write_all(b"HTTP/1.1 403 Forbidden\r\n\r\n").await?;
            return Err(io::Error::other("destination not permitted"));
        }
        if let Some(address) = proxy {
            let mut upstream = TcpStream::connect(address).await?;
            upstream
                .write_all(b"CONNECT chatgpt.com:443 HTTP/1.1\r\nHost: chatgpt.com:443\r\n\r\n")
                .await?;
            if !header(&mut upstream).await?.starts_with(b"HTTP/1.1 200 ") {
                return Err(io::Error::other("provider proxy refused CONNECT"));
            }
            Ok(upstream)
        } else {
            TcpStream::connect(("chatgpt.com", 443)).await
        }
    })
    .await??;
    client
        .write_all(b"HTTP/1.1 200 Connection established\r\n\r\n")
        .await?;
    tokio::io::copy_bidirectional(&mut client, &mut provider).await?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn reject_other_hosts_and_ports_before_connecting() {
        for destination in ["localhost:443", "chatgpt.com:80", "chatgpt.com.example:443"] {
            let (mut peer, relay) = UnixStream::pair().unwrap();
            peer.write_all(format!("CONNECT {destination} HTTP/1.1\r\n\r\n").as_bytes())
                .await
                .unwrap();
            assert!(tunnel(relay, None).await.is_err());
            assert!(
                header(&mut peer)
                    .await
                    .unwrap()
                    .starts_with(b"HTTP/1.1 403 ")
            );
        }
    }
}
