"""Serve a private loopback view of the application transcript, outside MemScope."""

import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Lock, Thread
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID

from markdown_it import MarkdownIt
from memscope_runner.fields import items, record, text
from memscope_runner.worker import read

from benchmarks.runner.image import ROOT
from benchmarks.walkthrough.retry import Retry
from benchmarks.walkthrough.traffic import sources

_ASSETS = {
    "/": ("index.html", "text/html"),
    "/desk.js": ("desk.js", "text/javascript"),
    "/desk.css": ("desk.css", "text/css"),
}
_EXERCISES = ("returns", "disclosure", "dispatch")


@lru_cache(maxsize=128)
def render_answer(body: str) -> str:
    """Render recorded Markdown while escaping HTML and omitting image loads."""
    return text(
        MarkdownIt("js-default", {"html": False}).disable("image").render(body)
    )


@lru_cache(maxsize=128)
def _finding_links(directory: Path, request: str) -> tuple[str, ...]:
    """Link to the public revisions retained when the application paused."""
    try:
        if UUID(request).hex != request:
            return ()
    except ValueError:
        return ()
    held = directory / "origin/tasks" / request / "held.json"
    if not held.is_file():
        return ()
    return tuple(
        "/findings?"
        + urlencode(
            {
                "view": "summary",
                "finding": f"{ref['id']}/{ref['revision']}",
            }
        )
        for ref in map(record, items(read(held)["findings"]))
    )


class Desk:
    """One scenario per installation. No read, approval or database credentials.

    The launch link can start one fixed simulation. A separate browser session
    with the Workbench owns the only decision that permits a native edit.
    """

    def __init__(self, root: Path, workbench: str) -> None:
        """Create a fresh start capability for a single disposable workload."""
        self.directory = root
        self.workbench = workbench + "/workbench"
        self.secret = secrets.token_urlsafe(24)
        self.ready = Event()
        self._lock = Lock()
        self.name = ""
        self.protect_replies = False
        self.choose_reply = False
        self._state = "idle"
        self._review_finished = False
        self._eligible: dict[str, Retry] = {}
        self._retry_states: dict[str, dict[str, str]] = {}
        self._retry_prompts: dict[str, str] = {}
        self.retries: SimpleQueue[tuple[str, Retry]] = SimpleQueue()
        installed = sources()
        self._sources = {name: installed[name] for name in _EXERCISES}

    def select(
        self, name: str, *, protect_replies: bool, choose_reply: bool = False
    ) -> bool:
        """Lock one installed input before granting any application work."""
        with self._lock:
            if self.ready.is_set() or name not in self._sources:
                return False
            self.name = name
            self.protect_replies = protect_replies
            self.choose_reply = choose_reply
            self._state = "running"
            self.ready.set()
            return True

    def register_retries(self, entries: dict[str, Retry]) -> None:
        """Publish only held read-only questions on verified independent copies."""
        with self._lock:
            self._eligible.update(entries)
            for request in entries:
                self._retry_states[request] = {"state": "available"}

    def finish_review(self) -> None:
        """Let an inactive page stop polling once no more offers can arrive."""
        with self._lock:
            self._review_finished = True

    def request_retry(self, request: str) -> bool:
        """Accept precisely one retry for a question offered by the owner."""
        with self._lock:
            if (retry := self._eligible.pop(request, None)) is None:
                return False
            self._retry_states[request] = {"state": "running"}
            self._retry_prompts[request] = text(retry.frame["question"])
            self.retries.put((request, retry))
            return True

    def finish_retry(self, request: str, answer: str | None) -> None:
        """Expose a render-safe reply or a failed isolated attempt."""
        result = (
            {"state": "complete", "html": render_answer(answer)}
            if answer is not None
            else {"state": "failed"}
        )
        with self._lock:
            self._retry_states[request] = result

    def finish(
        self,
        outcome: Literal[
            "complete", "interrupted", "answer_limit"
        ] = "complete",
    ) -> None:
        """The conversation finishes independently of any ongoing investigation."""
        with self._lock:
            if self._state == "running":
                self._state = outcome

    def snapshot(self) -> dict[str, object]:
        """Expose application turns only. Ignore an unfinished final line."""
        with self._lock:
            state, name = self._state, self.name
            replies = dict(self._retry_states)
            retry_prompts = tuple(self._retry_prompts.items())
            review_finished = self._review_finished
        result: dict[str, object] = {
            "workbench": self.workbench,
            "state": "interrupted" if state == "answer_limit" else state,
            "review_finished": review_finished,
        }
        if state == "answer_limit":
            result["reason"] = "The local agent reached its reply limit."
        if not name:
            result["sources"] = [
                {
                    "name": key,
                    "title": source.title,
                    "description": source.description,
                    "imported": source.selector is not None,
                }
                for key, source in self._sources.items()
            ]
            return result
        transcript = self.directory / "conversation.jsonl"
        turns: list[dict[str, object]] = []
        if transcript.is_file():
            with transcript.open("rb") as stream:
                for line in stream:
                    if not line.endswith(b"\n"):
                        break
                    row = record(json.loads(line))
                    role = text(row["role"])
                    body = text(row["text"])
                    if role == "assistant":
                        turns.append(
                            {"role": role, "html": render_answer(body)}
                        )
                    elif role == "held":
                        request = text(row["request_id"])
                        turns.append(
                            {
                                "role": role,
                                "id": request,
                                "reason": body,
                                "findings": _finding_links(
                                    self.directory, request
                                ),
                                "retry": replies.get(request, {}).get("state"),
                            }
                        )
                    else:
                        turns.append({"role": role, "text": body})
        for request, prompt in retry_prompts:
            turns.extend(
                (
                    {"role": "user", "text": prompt, "retry_of": request},
                    {"role": "retry_reply", "id": request, **replies[request]},
                )
            )
        result["turns"] = turns
        result["title"] = self._sources[name].title
        result["imported"] = self._sources[name].selector is not None
        return result


def _handler(desk: Desk) -> type[BaseHTTPRequestHandler]:
    """Allow only a bundled page to start a fixed, non-repeatable local run."""

    class Handler(BaseHTTPRequestHandler):
        """No CORS, generic file access, request interpolation or body logging."""

        def setup(self) -> None:
            self.request.settimeout(5)
            super().setup()

        def log_message(self, format: str, *args: object) -> None:
            """Avoid logging credentials and untrusted request paths."""

        def _send(
            self, status: int, mime: str = "text/plain", body: bytes = b""
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _host(self) -> str:
            address = self.server.server_address
            assert isinstance(address, tuple)
            return f"127.0.0.1:{address[1]}"

        def _allowed(self) -> bool:
            return self.headers.get(
                "Host"
            ) == self._host() and secrets.compare_digest(
                self.headers.get("Authorization", "").encode(),
                b"Bearer " + desk.secret.encode(),
            )

        def do_GET(self) -> None:
            """Send static assets or a private snapshot of this simulation."""
            if self.headers.get("Host") != self._host():
                return self._send(403)
            if self.path == "/theme.css":
                return self._send(
                    200,
                    "text/css",
                    (ROOT / "web/public/theme.css").read_bytes(),
                )
            if asset := _ASSETS.get(self.path):
                filename, mime = asset
                return self._send(
                    200,
                    mime,
                    (Path(__file__).parent / "desk" / filename).read_bytes(),
                )
            if self.path != "/status":
                return self._send(404)
            if not self._allowed():
                return self._send(403)
            self._send(
                200, "application/json", json.dumps(desk.snapshot()).encode()
            )

        def do_POST(self) -> None:
            """Start an installed input or enqueue an owner-bound retry."""
            if (
                not self._allowed()
                or self.path not in ("/start", "/retry")
                or self.headers.get("Origin") != f"http://{self._host()}"
            ):
                return self._send(403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if (
                    not 1 <= size <= 256
                    or self.headers.get("Content-Type") != "application/json"
                ):
                    return self._send(400)
                data = record(json.loads(self.rfile.read(size)))
                if self.path == "/retry" and set(data) == {"request"}:
                    ok = desk.request_retry(text(data["request"]))
                elif (
                    self.path == "/start"
                    and set(data)
                    == {"scenario", "protect_replies", "choose_reply"}
                    and isinstance(data["protect_replies"], bool)
                    and isinstance(data["choose_reply"], bool)
                ):
                    ok = desk.select(
                        text(data["scenario"]),
                        protect_replies=data["protect_replies"],
                        choose_reply=data["choose_reply"],
                    )
                else:
                    return self._send(400)
            except ValueError:
                return self._send(400)
            self._send(202 if ok else 409)

    return Handler


@contextmanager
def serve(desk: Desk, *, port: int = 5701) -> Iterator[str]:
    """Keep the private view open while the worker runs on the main thread."""
    with ThreadingHTTPServer(("127.0.0.1", port), _handler(desk)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/#{desk.secret}"
        finally:
            server.shutdown()
            thread.join()
