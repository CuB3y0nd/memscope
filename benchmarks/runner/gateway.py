"""Meter the fixed direct-answer qualification on a private Unix socket."""

import json
import math
import socket
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPException, HTTPResponse
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from time import monotonic
from typing import cast
from uuid import uuid4

from benchmark_agent.model.inventory import verify_models
from benchmark_agent.profile import (
    ANSWER_TIMEOUT_SECONDS,
    EMBEDDING_TIMEOUT_SECONDS,
    Answer,
    Embedding,
)

MODEL_SOCKET = "/run/memscope-model.sock"
CHAT = "/v1/chat/completions"
EMBED = "/v1/embeddings"
MAX_REQUEST = 64 * 1024
MAX_REPLY = 1024 * 1024
LOCAL_CONNECT_TIMEOUT = 2


@dataclass(frozen=True)
class EmbeddingGrant:
    """Permit one lookup of the exact application question on a pinned embedder."""

    profile: Embedding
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
    submitted_at: str | None
    model: str
    completed: bool
    cached_input_tokens: int | None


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


def _usage(reply: object, field: str) -> int | None:
    usage = reply.get("usage") if isinstance(reply, dict) else None
    value = usage.get(field) if isinstance(usage, dict) else None
    return value if type(value) is int and value >= 0 else None


def _cached_input(reply: object, total: int | None) -> int | None:
    usage = reply.get("usage") if isinstance(reply, dict) else None
    if not isinstance(usage, dict) or total is None:
        return None
    details = usage.get("prompt_tokens_details")
    value = details.get("cached_tokens") if isinstance(details, dict) else None
    return value if type(value) is int and 0 <= value <= total else None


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
        answer: Answer,
        embedding: EmbeddingGrant | None,
        questions: tuple[str, ...],
        model_questions: tuple[str, ...],
    ) -> None:
        self.port = port
        self.model = answer["name"]
        self.options = answer["options"]
        self.usage: list[Usage] = []
        self.embedding = embedding
        self.questions = questions
        self.model_questions = model_questions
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
            profile = self.embedding.profile
            if (
                type(query) is list
                and len(query) == 1
                and isinstance(text := query[0], str)
                and text
                in {
                    question.replace("\n", " ")
                    for question in self.questions or (self.embedding.query,)
                }
                and request
                == {
                    "model": profile["name"],
                    "input": query,
                    "encoding_format": "float",
                    "dimensions": profile["dimensions"],
                }
            ):
                return (path, text)
            return None
        if not isinstance(request, dict) or request.keys() != {
            "model",
            "messages",
            "store",
            *self.options,
        }:
            return None
        messages = request["messages"]
        valid = (
            request["model"] == self.model
            and request["store"] is False
            and request["temperature"] == self.options["temperature"]
            and type(request["temperature"]) in (int, float)
            and type(request["max_tokens"]) is int
            and request["max_tokens"] == self.options["max_tokens"]
            and type(request["seed"]) is int
            and request["seed"] == self.options["seed"]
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
        if self.model_questions and question not in self.model_questions:
            return None
        return (path, question if self.model_questions else "")

    def forward(
        self, reservation: tuple[str, str], body: bytes, model: str
    ) -> tuple[int, bytes]:
        """Reserve before forwarding and count failure and disconnects."""
        path, _ = reservation
        if reservation in self.reserved:
            return 429, b'{"error":"Model operation budget exhausted"}'
        self.reserved.add(reservation)
        request_id = uuid4().hex
        started = monotonic()
        submitted_at = None
        completed = False
        cached = None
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
                    self._provider.settimeout(
                        EMBEDDING_TIMEOUT_SECONDS
                        if path == EMBED
                        else ANSWER_TIMEOUT_SECONDS
                    )
                provider.request(
                    "POST", path, body, {"Content-Type": "application/json"}
                )
                submitted_at = datetime.now(UTC).isoformat()
                with provider.getresponse() as response:
                    provider_status = response.status
                    if provider_status == 200:
                        reply = _bounded_response(
                            response, interrupted=self._closing
                        )
                        document = json.loads(reply)
                        if path == EMBED and self._embedding_reply(document):
                            input_tokens = _usage(document, "prompt_tokens")
                            completed = True
                            return 200, reply
                        if (
                            path == CHAT
                            and isinstance(document, dict)
                            and document.get("model") == self.model
                        ):
                            input_tokens = _usage(document, "prompt_tokens")
                            output_tokens = _usage(
                                document, "completion_tokens"
                            )
                            cached = _cached_input(document, input_tokens)
                            completed = True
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
                    submitted_at,
                    model,
                    completed,
                    cached,
                )
            )
        return 502, b'{"error":"Pinned model request failed"}'

    def _embedding_reply(self, document: object) -> bool:
        """Accept one finite vector with the declared model and exact dimension."""
        if (
            self.embedding is None
            or not isinstance(document, dict)
            or document.get("model") != self.embedding.profile["name"]
        ):
            return False
        vectors = document.get("data")
        return (
            isinstance(vectors, list)
            and len(vectors) == 1
            and isinstance(row := vectors[0], dict)
            and row.get("index") == 0
            and isinstance(vector := row.get("embedding"), list)
            and len(vector) == self.embedding.profile["dimensions"]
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
        self._reply(*server.forward(reservation, body, request["model"]))


@contextmanager
def answer_gateway(
    port: int,
    answer: Answer,
    *,
    embedding: EmbeddingGrant | None = None,
    questions: tuple[str, ...] = (),
    model_questions: tuple[str, ...] | None = None,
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
    if model_questions is None:
        model_questions = questions
    if (
        len(questions) > 2
        or len(model_questions) != len(questions)
        or len(set(model_questions)) != len(questions)
        or any(not message.strip() for message in model_questions)
        or any(not question.strip() for question in questions)
        or len({q.replace("\n", " ") for q in questions}) != len(questions)
        or (
            embedding is not None
            and questions
            and questions[0] != embedding.query
        )
    ):
        raise ValueError(
            "Expected distinct reserved questions for the restored workload"
        )
    verify_models(
        f"http://127.0.0.1:{port}/v1",
        (answer,) if embedding is None else (answer, embedding.profile),
    )
    with TemporaryDirectory(prefix="memscope-model-") as scratch:
        address = Path(scratch) / "call.sock"
        with _Gateway(
            address, port, answer, embedding, questions, model_questions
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
