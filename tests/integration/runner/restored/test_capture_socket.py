"""Exercise the Runner's write-only evidence capability over real sockets."""

import socket
from collections.abc import Iterator
from contextlib import closing, contextmanager, suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep
from typing import ClassVar

import httpx

from benchmarks.runner.restored.capture_socket import capture_gateway

AUTH = "Bearer backend-fixture-token"
SDK_AUTH = "Bearer sdk-fixture-token"


class Journal(BaseHTTPRequestHandler):
    """Record the requests that reached the fixed Journal destination."""

    captured: ClassVar[list[tuple[str, str | None, bytes]]] = []

    def do_POST(self) -> None:
        """Acknowledge the unchanged request on the actual ingest boundary."""
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.captured.append(
            (self.path, self.headers.get("Authorization"), data)
        )
        result = (
            b'{"backend":null,"execution":null}'
            if self.path == "/v1/sdk/connect"
            else b""
        )
        self.send_response(200)
        self.end_headers()
        self.wfile.write(result)


@contextmanager
def journal() -> Iterator[int]:
    """Provide the downstream HTTP boundary on loopback."""
    Journal.captured = []
    with HTTPServer(("127.0.0.1", 0), Journal) as server:
        port = server.server_port
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield port
        finally:
            server.shutdown()
            thread.join()


def test_attempt_only_posts_reach_journal(tmp_path: Path) -> None:
    """Scope the attempt to its fixed destination, path and write token."""
    body = b'{"schema_version":1,"events":[]}'
    with (
        journal() as port,
        capture_gateway(tmp_path, port, frozenset({AUTH}), SDK_AUTH) as address,
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(address)),
        ) as client,
    ):
        assert (
            client.get(
                "/v1/events", headers={"Authorization": AUTH}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/events?other=1",
                headers={"Authorization": AUTH},
                content=body,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/events",
                headers={"Authorization": "Bearer other"},
                content=body,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/events",
                headers={"Authorization": AUTH},
                content=b"x" * (64 * 1024 + 1),
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/v1/sdk/connect", headers={"Authorization": AUTH}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/events", headers={"Authorization": SDK_AUTH}, content=body
            ).status_code
            == 403
        )
        assert not Journal.captured
        assert (
            client.post(
                "/v1/events", headers={"Authorization": AUTH}, content=body
            ).status_code
            == 200
        )
        confirmed = client.post(
            "/v1/sdk/connect", headers={"Authorization": SDK_AUTH}
        )
        assert confirmed.status_code == 200
        assert confirmed.json() == {"backend": None, "execution": None}
        assert Journal.captured == [
            ("/v1/events", AUTH, body),
            ("/v1/sdk/connect", SDK_AUTH, b""),
        ]
    assert not address.exists()


def test_shutdown_bounds_a_slow_capture_frame(tmp_path: Path) -> None:
    """An active guest that stalls a body cannot hold teardown open."""
    transmitting = Event()
    with journal() as port, closing(socket.socket(socket.AF_UNIX)) as peer:
        with capture_gateway(
            tmp_path, port, frozenset({AUTH}), SDK_AUTH
        ) as address:
            peer.connect(str(address))
            peer.sendall(
                b"POST /v1/events HTTP/1.1\r\nContent-Length: 128\r\n"
                + f"Authorization: {AUTH}\r\n\r\n".encode()
            )

            def send_slowly() -> None:
                with suppress(OSError):
                    for _ in range(48):
                        peer.sendall(b"x")
                        transmitting.set()
                        sleep(0.1)

            sender = Thread(target=send_slowly)
            sender.start()
            assert transmitting.wait(1)
            start = monotonic()
        assert monotonic() - start < 3
        sender.join(1)
        assert not sender.is_alive()
        assert not Journal.captured
