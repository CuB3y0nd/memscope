"""Meter the fixed direct-answer qualification on a private Unix socket."""

import json
import math
import socket
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPResponse
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from time import monotonic
from typing import cast
from uuid import uuid4

MODEL_SOCKET = "/run/memscope-model.sock"
CHAT = "/api/chat"
EMBED = "/api/embed"
MAX_REQUEST = 64 * 1024
MAX_REPLY = 1024 * 1024
LOCAL_CONNECT_TIMEOUT = 2
PROVIDER_TIMEOUT = 40


@dataclass(frozen=True)
class EmbeddingGrant:
    """Permit one lookup of the exact application question on a pinned embedder."""

    model: str
    digest: str
    dimensions: int
    query: str


@dataclass(frozen=True)
class Usage:
    """Evidence of one reserved gateway call, including provider failure."""

    request_id: str
    provider_status: int | None
    input_tokens: int | None
    output_tokens: int | None
    elapsed_seconds: float
    operation: str


@dataclass(frozen=True)
class ModelCapability:
    """Socket, usage, and local interruption for one gateway lifetime."""

    address: Path
    usage: list[Usage]
    interrupt: Callable[[], None]


def _unique_fields(items: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("Repeated JSON field")
    return fields


def _tokens(reply: dict[str, object], field: str) -> int | None:
    value = reply.get(field)
    return value if type(value) is int and value >= 0 else None


def _bounded_response(
    response: HTTPResponse, *, interrupted: Event | None = None
) -> bytes:
    """Read only a complete transport frame within the provider reply limit."""
    if response.length is not None:
        if response.length > MAX_REPLY:
            raise ValueError("Provider reply exceeds the body limit")
        # With a checked Content-Length, read() raises on premature EOF.
        return response.read()
    if (
        not response.chunked
        and response.getheader("Content-Length") is not None
    ):
        raise ValueError("Provider reply has an invalid Content-Length")
    body = response.read(MAX_REPLY + 1)
    if len(body) > MAX_REPLY:
        raise ValueError("Provider reply exceeds the body limit")
    if (
        not response.chunked
        and interrupted is not None
        and interrupted.is_set()
    ):
        raise ValueError(
            "An interrupted connection cannot frame a reply by EOF"
        )
    return body


class _Gateway(UnixStreamServer):
    """Own the single-call budget and bind it to one local pinned model."""

    def __init__(
        self,
        address: Path,
        port: int,
        model: str,
        options: dict[str, int],
        embedding: EmbeddingGrant | None,
        questions: tuple[str, ...],
    ) -> None:
        self.port = port
        self.model = model
        self.options = options
        self.usage: list[Usage] = []
        self.embedding = embedding
        self.questions = questions
        self.reserved: set[tuple[str, str]] = set()
        self._client: socket.socket | None = None
        self._provider: socket.socket | None = None
        self._lock = Lock()
        self._closing = Event()
        super().__init__(str(address), _Request)

    def get_request(self) -> tuple[socket.socket, str]:
        """Set a socket deadline and track the active reader for shutdown."""
        client, address = self.socket.accept()
        with self._lock:
            if self._closing.is_set():
                client.close()
                raise OSError("The gateway is shutting down")
            self._client = client
        client.settimeout(2)
        return client, cast(str, address)

    def close_request(
        self, request: socket.socket | tuple[bytes, socket.socket]
    ) -> None:
        """Forget a connection after closing it."""
        with self._lock:
            self._client = None
            super().close_request(request)

    def interrupt(self) -> None:
        """Close local I/O on both sides without waiting for accounting."""
        with self._lock:
            self._closing.set()
            for connection in (self._client, self._provider):
                if connection is not None:
                    with suppress(OSError):
                        connection.shutdown(socket.SHUT_RDWR)

    def handle_error(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: str,
    ) -> None:
        """A discarded client connection does not expose its input in logs."""

    def reservation(self, path: str, request: object) -> tuple[str, str] | None:
        """Allow only the original, tool-free direct answer wire request."""
        if path == EMBED:
            if not isinstance(request, dict) or self.embedding is None:
                return None
            query = request.get("input")
            if (
                isinstance(query, str)
                and query in (self.questions or (self.embedding.query,))
                and request == {"model": self.embedding.model, "input": query}
            ):
                return (path, query)
            return None
        if not isinstance(request, dict) or request.keys() != {
            "model",
            "messages",
            "tools",
            "stream",
            "think",
            "options",
        }:
            return None
        messages = request["messages"]
        options = request["options"]
        valid = (
            request["model"] == self.model
            and request["tools"] == []
            and request["stream"] is False
            and request["think"] is False
            and options == self.options
            and isinstance(options, dict)
            and all(type(value) in (int, float) for value in options.values())
            and isinstance(messages, list)
            and 2 <= len(messages) <= 3
            and all(
                isinstance(message, dict)
                and message.keys() == {"role", "content"}
                and message["role"] == role
                and isinstance(message["content"], str)
                for message, role in zip(
                    messages,
                    ("system",) + ("user",) * (len(messages) - 1),
                    strict=True,
                )
            )
        )

        if not valid:
            return None
        question = request["messages"][-1]["content"]
        if self.questions and question not in self.questions:
            return None
        return (path, question if self.questions else "")

    def forward(
        self, reservation: tuple[str, str], body: bytes
    ) -> tuple[int, bytes]:
        """Reserve before forwarding and count failure and disconnects."""
        path, _ = reservation
        if reservation in self.reserved:
            return 429, b'{"error":"Model operation budget exhausted"}'
        self.reserved.add(reservation)
        request_id = uuid4().hex
        started = monotonic()
        provider_status = None
        input_tokens = None
        output_tokens = None
        try:
            with closing(
                HTTPConnection(
                    "127.0.0.1", self.port, timeout=LOCAL_CONNECT_TIMEOUT
                )
            ) as provider:
                provider.connect()
                with self._lock:
                    if self._closing.is_set() or provider.sock is None:
                        raise OSError("The gateway is shutting down")
                    # HTTPConnection may transfer the live socket to a
                    # response reader. Keep it available for local shutdown.
                    self._provider = provider.sock
                    self._provider.settimeout(PROVIDER_TIMEOUT)
                provider.request(
                    "POST", path, body, {"Content-Type": "application/json"}
                )
                with provider.getresponse() as response:
                    provider_status = response.status
                    if provider_status == 200:
                        reply = _bounded_response(
                            response, interrupted=self._closing
                        )
                        document = json.loads(reply)
                        if path == EMBED and self._embedding_reply(document):
                            return 200, reply
                        if (
                            path == CHAT
                            and isinstance(document, dict)
                            and document.get("model") == self.model
                        ):
                            input_tokens = _tokens(
                                document, "prompt_eval_count"
                            )
                            output_tokens = _tokens(document, "eval_count")
                            return 200, reply
        except (
            OSError,
            HTTPException,
            OverflowError,
            ValueError,
            RecursionError,
        ):
            pass
        finally:
            with self._lock:
                self._provider = None
            self.usage.append(
                Usage(
                    request_id,
                    provider_status,
                    input_tokens,
                    output_tokens,
                    monotonic() - started,
                    path,
                )
            )
        return 502, b'{"error":"Pinned model request failed"}'

    def _embedding_reply(self, document: object) -> bool:
        """Accept one finite vector with the declared model and exact dimension."""
        if (
            self.embedding is None
            or not isinstance(document, dict)
            or document.get("model") != self.embedding.model
        ):
            return False
        vectors = document.get("embeddings")
        return (
            isinstance(vectors, list)
            and len(vectors) == 1
            and isinstance(vector := vectors[0], list)
            and len(vector) == self.embedding.dimensions
            and all(
                type(value) in (float, int) and math.isfinite(value)
                for value in vector
            )
        )


class _Request(BaseHTTPRequestHandler):
    """Reject noncanonical requests before forwarding the fixed operation."""

    def log_message(self, format: str, *args: object) -> None:
        """Keep supplied URLs, headers and inputs out of operational logs."""

    def _reply(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        """Check request path, transport framing and pinned model conditions."""
        if self.path not in (CHAT, EMBED):
            self._reply(403, b'{"error":"Unregistered model operation"}')
            return
        lengths = self.headers.get_all("Content-Length", [])
        if (
            self.headers.get("Transfer-Encoding") is not None
            or len(lengths) != 1
            or not lengths[0].isascii()
            or not lengths[0].isdecimal()
            or len(lengths[0]) > len(str(MAX_REQUEST))
        ):
            self._reply(400, b'{"error":"Invalid request framing"}')
            return
        length = int(lengths[0])
        if not 0 < length <= MAX_REQUEST:
            self._reply(413, b'{"error":"Request exceeds body limit"}')
            return
        body = self.rfile.read(length)
        try:
            request = json.loads(body, object_pairs_hook=_unique_fields)
        except ValueError, RecursionError:
            self._reply(400, b'{"error":"Invalid JSON request"}')
            return
        server = cast(_Gateway, self.server)
        reservation = server.reservation(self.path, request)
        if len(body) != length or reservation is None:
            self._reply(403, b'{"error":"Unregistered model request"}')
            return
        self._reply(*server.forward(reservation, body))


def _verify_model(port: int, model: str, digest: str) -> None:
    """Require the local provider to advertise the one approved model digest."""
    with closing(
        HTTPConnection("127.0.0.1", port, timeout=LOCAL_CONNECT_TIMEOUT)
    ) as provider:
        provider.request("GET", "/api/tags")
        with provider.getresponse() as response:
            if response.status != 200:
                raise ValueError("Could not verify local Ollama model identity")
            reply = json.loads(_bounded_response(response))
    models = reply.get("models") if isinstance(reply, dict) else None
    if not isinstance(models, list) or [
        entry.get("digest")
        for entry in models
        if isinstance(entry, dict) and entry.get("name") == model
    ] != [digest]:
        raise ValueError(
            "Local Ollama model digest differs from the approved profile"
        )


@contextmanager
def answer_gateway(
    port: int,
    model: str,
    digest: str,
    options: dict[str, int],
    *,
    embedding: EmbeddingGrant | None = None,
    questions: tuple[str, ...] = (),
) -> Iterator[ModelCapability]:
    """Bind one verified answer request to a disposable execution capability.

    The host creates a socket in a private directory. The container receives
    only that socket, mounted read-only. The gateway closes the capability
    and interrupts local provider I/O before removing the directory on exit.
    Missing HTTP status or token counts stay unknown. Closing the connection
    supplies no proof that the upstream stopped processing the request.
    Signal interruption at the execution deadline. The context waits for
    usage accounting and socket removal on exit.
    """
    if (
        len(questions) > 2
        or any(not question.strip() for question in questions)
        or len(set(questions)) != len(questions)
        or (
            embedding is not None
            and questions
            and questions[0] != embedding.query
        )
    ):
        raise ValueError(
            "Expected distinct reserved questions for the restored workload"
        )
    _verify_model(port, model, digest)
    if embedding is not None:
        _verify_model(port, embedding.model, embedding.digest)
    with TemporaryDirectory(prefix="memscope-model-") as scratch:
        address = Path(scratch) / "call.sock"
        with _Gateway(
            address, port, model, options, embedding, questions
        ) as server:
            # The private parent directory is host-only. Docker exposes only
            # this inode to the mapped non-root execution user.
            address.chmod(0o666)
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                yield ModelCapability(address, server.usage, server.interrupt)
            finally:
                server.interrupt()
                server.shutdown()
                thread.join()
