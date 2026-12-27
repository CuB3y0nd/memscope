"""Capture and replay the Benchmark Agent's bounded model transport."""

import json
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import UnixStreamServer
from threading import Thread

from benchmark_agent.profile import (
    ANSWER_TIMEOUT_SECONDS,
    EMBEDDING_TIMEOUT_SECONDS,
    PROFILE,
)
from memscope_runner.fields import items, record, text

from benchmarks.runner.gateway import (
    CHAT,
    EMBED,
    MAX_REPLY,
    MAX_REQUEST,
    ModelCapability,
)
from benchmarks.runner.restored.responses import decode_object

_MODELS = {
    CHAT: {PROFILE["answer"]["name"], PROFILE["extraction"]["name"]},
    EMBED: {PROFILE["embedding"]["name"]},
}
_MAX_CALLS = 32
_MAX_RECORDING = 16 * MAX_REPLY


@dataclass(frozen=True)
class Exchange:
    """Complete request and successful response at the actual provider boundary."""

    route: str
    request: dict[str, object]
    response: dict[str, object]


def _admit(route: str, request: dict[str, object]) -> None:
    if (
        route not in _MODELS
        or request.get("model") not in _MODELS[route]
        or request.get("stream", False) is not False
    ):
        raise ValueError("The request leaves the recorded model capability")


@dataclass
class ModelRecording:
    """Retain calls only while one approved original task is in flight."""

    calls: list[Exchange] | None = None
    size: int = 0
    failure: str | None = None

    def begin(self) -> None:
        """Open an empty window at the owner-verified task boundary."""
        if self.calls is not None:
            raise ValueError("A model recording is already active")
        self.calls = []
        self.size = 0
        self.failure = None

    def end(self) -> list[dict[str, object]]:
        """Return the complete window or reject incomplete dependency evidence."""
        calls, self.calls = self.calls, None
        if self.failure or not calls:
            raise ValueError(self.failure or "The task recorded no model calls")
        return [asdict(call) for call in calls]

    def retain(self, call: Exchange, size: int) -> None:
        """Fail qualification visibly when the bounded recording fills."""
        if self.calls is None or self.failure:
            return
        self.size += size
        if self.size > _MAX_RECORDING or len(self.calls) >= _MAX_CALLS:
            self.failure = "The task exceeded its model recording budget"
            return
        self.calls.append(call)


@dataclass
class Playback:
    """Consume each original exchange exactly once, in observed order."""

    calls: tuple[Exchange, ...]
    index: int = 0
    diverged: bool = False

    @classmethod
    def parse(cls, value: object) -> "Playback":
        """Validate a private recording before opening the replay socket."""
        calls = []
        for row in map(record, items(value)):
            route, request = text(row["route"]), record(row["request"])
            _admit(route, request)
            calls.append(Exchange(route, request, record(row["response"])))
        if not 1 <= len(calls) <= _MAX_CALLS:
            raise ValueError(
                "The replay requires a bounded complete model recording"
            )
        return cls(tuple(calls))

    def consume(
        self, route: str, request: dict[str, object]
    ) -> dict[str, object]:
        """Return the recorded reply and latch any extra or different call."""
        if self.diverged or self.index >= len(self.calls):
            self.diverged = True
            raise ValueError("The replay attempted an unrecorded model call")
        expected = self.calls[self.index]
        if (expected.route, expected.request) != (route, request):
            self.diverged = True
            raise ValueError(
                "The replay model request differed from the recording"
            )
        self.index += 1
        return expected.response

    def finish(self) -> None:
        """Require every dependency without making any new provider call."""
        if self.diverged or self.index != len(self.calls):
            raise ValueError(
                "The recorded dependency sequence was not reproduced"
            )


def _handler(
    reply: Callable[[str, dict[str, object], bytes], tuple[int, bytes]],
    invalid: Callable[[], None],
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, format: str, *args: object) -> None:
            """Keep model content out of ambient logs."""

        def do_POST(self) -> None:  # noqa: N802
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length <= MAX_REQUEST:
                    raise ValueError("Model request length is invalid")
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError("Incomplete model request")
                request = decode_object(raw)
                _admit(self.path, request)
                status, body = reply(self.path, request, raw)
            except KeyError, TypeError, ValueError, OSError:
                invalid()
                status, body = (
                    409,
                    b'{"error":"Model dependency could not be verified"}',
                )
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


@contextmanager
def record_model_calls(
    provider_port: int,
    *,
    controlled_reply: Callable[[str, dict[str, object]], bytes | None]
    | None = None,
) -> Iterator[tuple[str, ModelRecording]]:
    """Relay ordinary local model calls and retain a bounded task-local window."""
    recording = ModelRecording()

    def forward(
        route: str, request: dict[str, object], raw: bytes
    ) -> tuple[int, bytes]:
        if controlled_reply is not None:
            body = controlled_reply(route, request)
            if body is not None:
                recording.retain(
                    Exchange(route, request, decode_object(body)),
                    len(raw) + len(body),
                )
                return 200, body
        with closing(
            HTTPConnection(
                "127.0.0.1",
                provider_port,
                timeout=(
                    EMBEDDING_TIMEOUT_SECONDS
                    if route == EMBED
                    else ANSWER_TIMEOUT_SECONDS
                ),
            )
        ) as connection:
            connection.request(
                "POST", route, raw, {"Content-Type": "application/json"}
            )
            with connection.getresponse() as response:
                body = response.read(MAX_REPLY + 1)
                if response.status != 200 or len(body) > MAX_REPLY:
                    if recording.calls is not None:
                        recording.failure = (
                            "The original model reply was incomplete"
                        )
                    if len(body) <= MAX_REPLY:
                        return response.status, body
                    return (
                        502,
                        b'{"error":"The local provider did not return a complete reply"}',
                    )
                recording.retain(
                    Exchange(route, request, decode_object(body)),
                    len(raw) + len(body),
                )
                return response.status, body

    def invalid() -> None:
        if recording.calls is not None:
            recording.failure = (
                "The original model exchange failed qualification"
            )

    with HTTPServer(("127.0.0.1", 0), _handler(forward, invalid)) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", recording
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def replay_model_calls(
    address: Path, playback: Playback
) -> Iterator[ModelCapability]:
    """Give the guest recorded replies over a socket with no upstream route."""

    def replay(
        route: str, request: dict[str, object], _raw: bytes
    ) -> tuple[int, bytes]:
        return 200, json.dumps(playback.consume(route, request)).encode()

    def invalid() -> None:
        playback.diverged = True

    with UnixStreamServer(str(address), _handler(replay, invalid)) as server:
        address.chmod(0o666)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield ModelCapability(address, [], lambda: None)
        finally:
            server.shutdown()
            thread.join()
