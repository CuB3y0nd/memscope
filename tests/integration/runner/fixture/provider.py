"""Offer a synchronized local HTTP provider for gateway qualification."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from benchmark_agent.profile import Answer, Embedding

_FIXTURE_GGUF = b"fixture model content"
DIGEST = sha256(_FIXTURE_GGUF).hexdigest()


def answer_profile(model: str) -> Answer:
    """Build the expected configuration for an offline answer model."""
    return {
        "name": model,
        "file": f"{model}.gguf",
        "sha256": DIGEST,
        "context_tokens": 128,
        "options": {"temperature": 0, "max_tokens": 8, "seed": 42},
    }


def embedding_profile(model: str) -> Embedding:
    """Build the expected configuration for an offline embedding model."""
    return {
        "name": model,
        "file": f"{model}.gguf",
        "sha256": DIGEST,
        "context_tokens": 128,
        "dimensions": 3,
    }


@dataclass(frozen=True)
class PendingResponse:
    """Record receipt and TCP closure without returning an HTTP response."""

    received: Event = field(default_factory=Event)
    disconnected: Event = field(default_factory=Event)


@contextmanager
def provider(
    model: str,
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
    model_files: dict[str, Path] = {}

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
            assert self.path == "/v1/models"
            entries = []
            for alias, path in model_files.items():
                extra = (
                    [
                        "--embeddings",
                        "--pooling",
                        "last",
                        "--batch-size",
                        "128",
                        "--ubatch-size",
                        "128",
                    ]
                    if alias == embedding_model
                    else ["--reasoning", "off"]
                )
                entries.append(
                    {
                        "id": alias,
                        "owned_by": "llamacpp",
                        "status": {
                            "args": [
                                "--model",
                                str(path),
                                "--ctx-size",
                                "128",
                                "--parallel",
                                "1",
                                "--no-context-shift",
                                "--no-cache-prompt",
                                "--cache-ram",
                                "0",
                                *extra,
                            ],
                        },
                    }
                )
            self._json(200, {"data": entries})

        def do_POST(self) -> None:
            """Record a request and return the selected provider outcome."""
            assert self.path in ("/v1/chat/completions", "/v1/embeddings")
            assert "Authorization" not in self.headers
            posted.append(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/v1/embeddings":
                assert embedding_model is not None
                self._json(
                    status,
                    {
                        "model": embedding_model,
                        "data": [
                            {
                                "index": 0,
                                "embedding": embedding_values
                                if embedding_values is not None
                                else [0.1, 0.2, 0.3],
                            }
                        ],
                        "usage": {"prompt_tokens": 2},
                    },
                )
                return
            if pending is None:
                self._json(
                    status,
                    {
                        "model": model,
                        "usage": {
                            "prompt_tokens": 10,
                            "completion_tokens": 3,
                            "prompt_tokens_details": {"cached_tokens": 4},
                        },
                    },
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

    with (
        TemporaryDirectory(prefix="memscope-model-fixture-") as directory,
        HTTPServer(("127.0.0.1", 0), Handler) as server,
    ):
        for name in (model, embedding_model):
            if name is not None:
                path = Path(directory) / f"{name}.gguf"
                path.write_bytes(_FIXTURE_GGUF)
                model_files[name] = path
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_port, posted
        finally:
            server.shutdown()
            thread.join()
