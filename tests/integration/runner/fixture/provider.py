"""Offer a synchronized local HTTP provider for gateway qualification."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Event, Thread


@dataclass(frozen=True)
class PendingResponse:
    """Record receipt and TCP closure without returning an HTTP response."""

    received: Event = field(default_factory=Event)
    disconnected: Event = field(default_factory=Event)


@contextmanager
def provider(
    model: str,
    digest: str,
    status: int = 200,
    *,
    pending: PendingResponse | None = None,
    truncate_reply: bool = False,
    embedding_model: str | None = None,
    embedding_values: list[float | int] | None = None,
) -> Iterator[tuple[int, list[bytes]]]:
    """Expose one loopback provider and retain each actual POST body.

    Args:
        model: The identity advertised by the provider.
        digest: The expected digest for the model identity check.
        status: The HTTP status to return in the immediate response mode.
        pending: Observe one connection held open without an HTTP response.
        truncate_reply: Advertise one byte more than the actual chat response.
        embedding_model: Optional approved model for the embedding fixture.
        embedding_values: Explicit provider coordinates for response validation.

    Yields:
        The bound loopback port and the actual chat requests seen. The server
        closes at context exit. A held response has a bounded socket wait if
        the caller fails to terminate the connection.
    """
    posted: list[bytes] = []

    class Handler(BaseHTTPRequestHandler):
        def _json(
            self,
            code: int,
            document: dict[str, object],
            *,
            truncate: bool = False,
        ) -> None:
            content = json.dumps(document).encode()
            self.send_response(code)
            self.send_header(
                "Content-Length", str(len(content) + int(truncate))
            )
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self) -> None:
            """Answer only the host model identity check."""
            assert self.path == "/api/tags"
            models = [{"name": model, "digest": digest}]
            if embedding_model is not None:
                models.append({"name": embedding_model, "digest": digest})
            self._json(200, {"models": models})

        def do_POST(self) -> None:
            """Record a request and return the selected provider outcome."""
            assert self.path in ("/api/chat", "/api/embed")
            assert "Authorization" not in self.headers
            posted.append(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/embed":
                assert embedding_model is not None
                self._json(
                    status,
                    {
                        "model": embedding_model,
                        "embeddings": [
                            embedding_values
                            if embedding_values is not None
                            else [0.1, 0.2, 0.3]
                        ],
                    },
                )
                return
            if pending is None:
                self._json(
                    status,
                    {"model": model, "prompt_eval_count": 10, "eval_count": 3},
                    truncate=truncate_reply,
                )
                return
            pending.received.set()
            self.connection.settimeout(10)
            try:
                remainder = self.connection.recv(1)
            except ConnectionResetError:
                remainder = b""
            except TimeoutError:
                return
            if not remainder:
                pending.disconnected.set()

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_port, posted
        finally:
            server.shutdown()
            thread.join()
