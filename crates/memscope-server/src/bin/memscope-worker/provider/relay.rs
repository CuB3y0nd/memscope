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
    evidence: Option<PathBuf>,
    tasks: JoinSet<io::Result<()>>,
}

impl ProviderRelay {
    /// Start one disposable listener for the isolated account session.
    pub(super) fn open(destinations: &'static [&'static str]) -> io::Result<Self> {
        let directory = std::env::temp_dir().join(format!("memscope-{}", Uuid::new_v4()));
        DirBuilder::new().mode(0o700).create(&directory)?;
        let mut relay = Self {
            provider: directory.join("provider.sock"),
            directory,
            evidence: None,
            tasks: JoinSet::new(),
        };
        let provider = listen_socket(&relay.provider)?;
        relay
            .tasks
            .spawn(listen(provider, local_proxy()?, destinations));
        Ok(relay)
    }
    /// Attach the one already admitted MCP session to an independent local socket.
    pub(super) fn expose(
        &mut self,
        session: memscope_server::InvestigationMcp,
    ) -> io::Result<&std::path::Path> {
        let path = self.directory.join("journal.sock");
        let listener = listen_socket(&path)?;
        self.tasks.spawn(async move {
            let (stream, _) = listener.accept().await?;
            let (input, output) = stream.into_split();
            session.serve(input, output).await
        });
        Ok(self.evidence.insert(path))
    }
}

impl Drop for ProviderRelay {
    fn drop(&mut self) {
        self.tasks.abort_all();
        let _ = fs::remove_file(&self.provider);
        if let Some(path) = &self.evidence {
            let _ = fs::remove_file(path);
        }
        let _ = fs::remove_dir(&self.directory);
    }
}

fn listen_socket(path: &std::path::Path) -> io::Result<UnixListener> {
    let listener = UnixListener::bind(path)?;
    if let Err(error) = fs::set_permissions(path, Permissions::from_mode(0o666)) {
        let _ = fs::remove_file(path);
        return Err(error);
    }
    Ok(listener)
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
async fn listen(
    listener: UnixListener,
    proxy: Option<SocketAddr>,
    destinations: &'static [&'static str],
) -> io::Result<()> {
    let mut connections = JoinSet::new();
    loop {
        tokio::select! {
            Some(_) = connections.join_next(), if !connections.is_empty() => {},
            connection = listener.accept(), if connections.len() < 8 => {
                let (stream, _) = connection?;
                connections.spawn(tunnel(stream, proxy, destinations));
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
async fn tunnel(
    mut client: UnixStream,
    proxy: Option<SocketAddr>,
    destinations: &[&str],
) -> io::Result<()> {
    let mut provider = timeout(Duration::from_secs(12), async {
        let request = header(&mut client).await?;
        let Some(host) = destinations.iter().find(|host| {
            request.starts_with(format!("CONNECT {host}:443 HTTP/1.1\r\n").as_bytes())
        }) else {
            client.write_all(b"HTTP/1.1 403 Forbidden\r\n\r\n").await?;
            return Err(io::Error::other("destination not permitted"));
        };
        if let Some(address) = proxy {
            let mut upstream = TcpStream::connect(address).await?;
            upstream
                .write_all(
                    format!("CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n").as_bytes(),
                )
                .await?;
            if !header(&mut upstream).await?.starts_with(b"HTTP/1.1 200 ") {
                return Err(io::Error::other("provider proxy refused CONNECT"));
            }
            Ok(upstream)
        } else {
            TcpStream::connect((*host, 443)).await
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
    async fn rejects_any_connect_destination_outside_the_selected_provider() {
        let controls = [
            (&["chatgpt.com"][..], "localhost:443"),
            (&["chatgpt.com"][..], "chatgpt.com:80"),
            (&["chatgpt.com"][..], "chatgpt.com.example:443"),
            (&["api.kimi.com"][..], "chatgpt.com:443"),
            (&["api.kimi.com"][..], "auth.kimi.com:443"),
            (&["api.kimi.com"][..], "api.kimi.com:80"),
        ];
        for (host, destination) in controls {
            let (mut peer, relay) = UnixStream::pair().unwrap();
            peer.write_all(format!("CONNECT {destination} HTTP/1.1\r\n\r\n").as_bytes())
                .await
                .unwrap();
            assert!(tunnel(relay, None, host).await.is_err());
            assert!(
                header(&mut peer)
                    .await
                    .unwrap()
                    .starts_with(b"HTTP/1.1 403 ")
            );
        }
    }
}
