"""Relay SDK ingestion through a private attempt socket without a read grant."""

import socket
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager, suppress
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import UnixStreamServer
from threading import Thread, Timer
from typing import cast

import httpx

CAPTURE_SOCKET = "/run/memscope-capture.sock"
CAPTURE_ORIGIN = "http://127.0.0.1:5701"
_EVENTS = "/v1/events"
_MAX_BATCH = 64 * 1024
_FRAME_SECONDS = 2.0


@contextmanager
def _frame_deadline(connection: socket.socket) -> Iterator[None]:
    """Interrupt a frame even if a peer keeps resetting socket idle timeouts."""

    def interrupt() -> None:
        with suppress(OSError):
            connection.shutdown(socket.SHUT_RDWR)

    timer = Timer(_FRAME_SECONDS, interrupt)
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


class _CaptureRequest(BaseHTTPRequestHandler):
    """Accept one framed SDK batch and return only the commit status."""

    timeout = 1

    def handle(self) -> None:
        """Bound the whole request, including header and body parsing."""
        with _frame_deadline(self.connection):
            super().handle()

    def log_message(self, format: str, *args: object) -> None:
        """Keep task-controlled headers and paths out of diagnostic output."""

    def do_GET(self) -> None:
        """Reject read requests at both relay ends."""
        self._status(403)

    def do_POST(self) -> None:
        """Check destination and framing before passing the unchanged bytes."""
        server = cast("_CaptureServer | _GuestServer", self.server)
        token = self.headers.get_all("Authorization", [])
        if self.path != _EVENTS or len(token) != 1:
            self._status(403)
            return
        sizes = self.headers.get_all("Content-Length", [])
        if (
            len(sizes) != 1
            or not sizes[0].isascii()
            or not sizes[0].isdecimal()
            or len(sizes[0]) > len(str(_MAX_BATCH))
            or not 0 < int(sizes[0]) <= _MAX_BATCH
            or self.headers.get("Transfer-Encoding") is not None
        ):
            self._status(400)
            return
        data = self.rfile.read(int(sizes[0]))
        if len(data) != int(sizes[0]):
            self._status(400)
            return
        self._status(server.forward(token[0], data))

    def _status(self, code: int) -> None:
        """Respond without reserving bytes for provider or Journal details."""
        self.send_response_only(code)
        self.send_header("Content-Length", "0")
        self.end_headers()


class _CaptureServer(UnixStreamServer):
    """Hold the fixed host-side Journal destination and per-attempt grants."""

    def __init__(
        self, address: Path, port: int, authorizations: frozenset[str]
    ) -> None:
        self.port = port
        self.authorizations = authorizations
        super().__init__(str(address), _CaptureRequest)

    def forward(self, authorization: str, data: bytes) -> int:
        """Deliver only approved writes to the disposable localhost Journal."""
        if authorization not in self.authorizations:
            return 403
        try:
            with closing(
                HTTPConnection("127.0.0.1", self.port, timeout=1)
            ) as client:
                client.connect()
                if client.sock is None:
                    return 502
                with _frame_deadline(client.sock):
                    client.request(
                        "POST",
                        _EVENTS,
                        data,
                        {
                            "Authorization": authorization,
                            "Content-Type": "application/json",
                        },
                    )
                    with client.getresponse() as result:
                        return result.status
        except OSError, HTTPException:
            return 502

    def handle_error(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: str,
    ) -> None:
        """A disconnected guest can retry after an unconfirmed delivery."""


class _GuestServer(HTTPServer):
    """Give the unmodified SDK its expected loopback HTTP ingest origin."""

    def __init__(self, forward: Callable[[str, bytes], int]) -> None:
        self.forward = forward
        super().__init__(("127.0.0.1", 5701), _CaptureRequest)


@contextmanager
def capture_gateway(
    directory: Path,
    journal_port: int,
    authorizations: frozenset[str],
) -> Iterator[Path]:
    """Open a disposable local capability for only these ingest bearers.

    The owner holds direct access to the socket's private parent directory.
    The trusted launcher mounts only the socket inode inside an isolated
    worker. No other upstream URL, Journal reads, or response body is exposed.
    """
    if not 1 <= journal_port <= 65535 or not authorizations:
        raise ValueError(
            "A fixed loopback Journal and write grants are required"
        )
    address = directory / "capture.sock"
    with _CaptureServer(address, journal_port, authorizations) as relay:
        address.chmod(0o666)
        worker = Thread(target=relay.serve_forever)
        worker.start()
        try:
            yield address
        finally:
            relay.shutdown()
            worker.join()
            address.unlink()


@contextmanager
def guest_capture() -> Iterator[None]:
    """Serve the ordinary SDK in its isolated namespace via a mounted socket."""
    with httpx.Client(
        transport=httpx.HTTPTransport(uds=CAPTURE_SOCKET),
        base_url="http://capture",
        trust_env=False,
        timeout=1,
    ) as client:

        def forward(authorization: str, data: bytes) -> int:
            try:
                return client.post(
                    _EVENTS,
                    content=data,
                    headers={"Authorization": authorization},
                ).status_code
            except httpx.TransportError:
                return 502

        with _GuestServer(forward) as relay:
            worker = Thread(target=relay.serve_forever)
            worker.start()
            try:
                yield
            finally:
                relay.shutdown()
                worker.join()
