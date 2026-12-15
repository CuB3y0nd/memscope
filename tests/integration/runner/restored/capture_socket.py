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
_CONNECT = "/v1/sdk/connect"
_MAX_CONNECTION = 20 * 1024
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
    """Relay bounded SDK connection and ingest requests."""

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
        if self.path not in (_EVENTS, _CONNECT) or len(token) != 1:
            self._status(403)
            return
        sizes = self.headers.get_all("Content-Length", [])
        if (
            len(sizes) != 1
            or not sizes[0].isascii()
            or not sizes[0].isdecimal()
            or len(sizes[0]) > len(str(_MAX_BATCH))
            or int(sizes[0]) > _MAX_BATCH
            or (int(sizes[0]) == 0) != (self.path == _CONNECT)
            or self.headers.get("Transfer-Encoding") is not None
        ):
            self._status(400)
            return
        data = self.rfile.read(int(sizes[0]))
        if len(data) != int(sizes[0]):
            self._status(400)
            return
        status, response = server.forward(self.path, token[0], data)
        self._status(status, response)

    def _status(self, code: int, body: bytes = b"") -> None:
        """Return a status and only the approved SDK connection response."""
        self.send_response_only(code)
        self.send_header("Content-Length", str(len(body)))
        if body:
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)


class _CaptureServer(UnixStreamServer):
    """Hold the fixed host-side Journal destination and per-attempt grants."""

    def __init__(
        self,
        address: Path,
        port: int,
        authorizations: frozenset[str],
        connection_authorization: str,
    ) -> None:
        self.port = port
        self.authorizations = authorizations
        self.connection_authorization = connection_authorization
        super().__init__(str(address), _CaptureRequest)

    def forward(
        self, path: str, authorization: str, data: bytes
    ) -> tuple[int, bytes]:
        """Forward exact attempt credentials to their fixed Journal operation."""
        if path == _CONNECT:
            allowed = authorization == self.connection_authorization
        else:
            allowed = path == _EVENTS and authorization in self.authorizations
        if not allowed:
            return 403, b""
        try:
            with closing(
                HTTPConnection("127.0.0.1", self.port, timeout=1)
            ) as client:
                client.connect()
                if client.sock is None:
                    return 502, b""
                with _frame_deadline(client.sock):
                    client.request(
                        "POST",
                        path,
                        data,
                        {
                            "Authorization": authorization,
                            "Content-Type": "application/json",
                        },
                    )
                    with client.getresponse() as result:
                        body = (
                            result.read(_MAX_CONNECTION + 1)
                            if path == _CONNECT and result.status == 200
                            else b""
                        )
                        if len(body) > _MAX_CONNECTION:
                            return 502, b""
                        return result.status, body
        except OSError, HTTPException:
            return 502, b""

    def handle_error(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: str,
    ) -> None:
        """A disconnected guest can retry after an unconfirmed delivery."""


class _GuestServer(HTTPServer):
    """Give the unmodified SDK its expected loopback HTTP ingest origin."""

    def __init__(
        self, forward: Callable[[str, str, bytes], tuple[int, bytes]]
    ) -> None:
        self.forward = forward
        super().__init__(("127.0.0.1", 5701), _CaptureRequest)


@contextmanager
def capture_gateway(
    directory: Path,
    journal_port: int,
    authorizations: frozenset[str],
    connection_authorization: str,
) -> Iterator[Path]:
    """Open a private socket for this attempt's SDK connection and writes.

    The launcher mounts only the socket in the isolated worker. The relay
    forwards neither Journal reads nor writes with the SDK connection token.
    """
    if not 1 <= journal_port <= 65535 or not authorizations:
        raise ValueError(
            "A fixed loopback Journal and write grants are required"
        )
    address = directory / "capture.sock"
    with _CaptureServer(
        address, journal_port, authorizations, connection_authorization
    ) as relay:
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

        def forward(
            path: str, authorization: str, data: bytes
        ) -> tuple[int, bytes]:
            try:
                with client.stream(
                    "POST",
                    path,
                    content=data,
                    headers={"Authorization": authorization},
                ) as response:
                    body = bytearray()
                    if path == _CONNECT and response.status_code == 200:
                        for piece in response.iter_raw(
                            chunk_size=_MAX_CONNECTION
                        ):
                            body.extend(piece)
                            if len(body) > _MAX_CONNECTION:
                                return 502, b""
                    return response.status_code, bytes(body)
            except httpx.TransportError:
                return 502, b""

        with _GuestServer(forward) as relay:
            worker = Thread(target=relay.serve_forever)
            worker.start()
            try:
                yield
            finally:
                relay.shutdown()
                worker.join()
