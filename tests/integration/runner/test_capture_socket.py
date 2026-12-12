"""Exercise the Runner's write-only evidence capability over real sockets."""

from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import ClassVar

import httpx

from runner.restored.capture_socket import capture_gateway

AUTH = "Bearer backend-fixture-token"


class Journal(BaseHTTPRequestHandler):
    """Record the requests that reached the fixed Journal destination."""

    captured: ClassVar[list[tuple[str, str | None, bytes]]] = []

    def do_POST(self) -> None:
        """Acknowledge the unchanged request on the actual ingest boundary."""
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.captured.append(
            (self.path, self.headers.get("Authorization"), data)
        )
        self.send_response(200)
        self.end_headers()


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
        capture_gateway(tmp_path, port, frozenset({AUTH})) as address,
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
        assert not Journal.captured
        assert (
            client.post(
                "/v1/events", headers={"Authorization": AUTH}, content=body
            ).status_code
            == 200
        )
        assert Journal.captured == [("/v1/events", AUTH, body)]
    assert not address.exists()
