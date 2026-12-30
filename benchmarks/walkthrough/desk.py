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

from markdown_it import MarkdownIt
from memscope_runner.fields import items, record, text
from memscope_runner.worker import read

from benchmarks.runner.image import ROOT
from benchmarks.walkthrough.retry import (
    Retry,
    VersionFinding,
    available_retries,
    held_questions,
)
from benchmarks.walkthrough.traffic import sources

_ASSETS = {
    "/": ("index.html", "text/html"),
    "/desk.js": ("desk.js", "text/javascript"),
    "/desk.css": ("desk.css", "text/css"),
}
_REPAIR_NEGATIVE = frozenset({"aspen-unverified-hosting"})


@lru_cache(maxsize=128)
def render_answer(body: str) -> str:
    """Render recorded Markdown while escaping HTML and omitting image loads."""
    return text(
        MarkdownIt("js-default", {"html": False}).disable("image").render(body)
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
        self._state = "idle"
        self._review_state: Literal["running", "complete", "interrupted"] = (
            "running"
        )
        self._published: dict[str, VersionFinding] = {}
        self._eligible: dict[str, Retry] = {}
        self._retry_states: dict[str, dict[str, str]] = {}
        self._retry_prompts: dict[str, str] = {}
        self.retries: SimpleQueue[tuple[str, Retry]] = SimpleQueue()
        self._sources = sources()

    def select(self, name: str, *, protect_replies: bool) -> bool:
        """Lock one installed input before granting any application work."""
        with self._lock:
            if self.ready.is_set() or name not in self._sources:
                return False
            self.name = name
            self.protect_replies = protect_replies
            self._state = "running"
            self.ready.set()
            return True

    def register_retries(self, entries: dict[str, Retry]) -> None:
        """Publish only held read-only questions on verified independent copies."""
        with self._lock:
            for request, retry in entries.items():
                if request not in self._retry_states:
                    self._eligible[request] = retry
                    self._retry_states[request] = {"state": "available"}

    def publish_finding(self, finding: VersionFinding) -> None:
        """Link exact paused recalls as soon as independent review settles."""
        with self._lock:
            self._published[finding.reference[0]] = finding

    def publish_verified_repair(
        self, reference: tuple[str, str], repair: Path
    ) -> None:
        """Offer a retry using the same Finding proof as the transcript."""
        proposal = record(read(repair / "comparison.json")["proposal"])
        repaired = {}
        for edit in map(record, items(proposal.get("related_edits", []))):
            finding = record(edit["finding"])
            repaired[(text(finding["id"]), text(finding["revision"]))] = repair
        if proposal.get("replacement") is not None:
            repaired[reference] = repair
        with self._lock:
            published = tuple(self._published.values())
        self.register_retries(
            available_retries(self.directory, repaired, published)
        )

    def finish_review(self, *, interrupted: bool = False) -> None:
        """Finish polling and retain whether background processing stopped early."""
        with self._lock:
            self._review_state = "interrupted" if interrupted else "complete"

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
            published = tuple(self._published.values())
            retry_prompts = tuple(self._retry_prompts.items())
            review_state = self._review_state
        result: dict[str, object] = {
            "workbench": self.workbench,
            "state": "interrupted" if state == "answer_limit" else state,
            "review_finished": review_state != "running",
        }
        if state == "answer_limit":
            result["reason"] = "The local agent reached its reply limit."
        if not name:
            result["sources"] = [
                {
                    "name": key,
                    "title": source.scenario.title,
                    "description": source.scenario.description,
                    "category": source.category,
                    "repair_negative": key in _REPAIR_NEGATIVE,
                }
                for key, source in self._sources.items()
            ]
            return result
        transcript = self.directory / "conversation.jsonl"
        turns: list[dict[str, object]] = []
        if transcript.is_file():
            paused = held_questions(self.directory, published)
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
                        hold = paused.get(request)
                        reason = body
                        if (
                            body == "memory_review_waiting"
                            and review_state == "interrupted"
                            and (hold is None or not hold.findings)
                        ):
                            reason = "memory_review_interrupted"
                        turns.append(
                            {
                                "role": role,
                                "id": request,
                                "reason": reason,
                                "findings": tuple(
                                    "/findings?"
                                    + urlencode(
                                        {"finding": f"{identity}/{revision}"}
                                    )
                                    for identity, revision in (
                                        hold.findings
                                        if hold is not None
                                        else ()
                                    )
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
        result["title"] = self._sources[name].scenario.title
        result["repair_negative"] = name in _REPAIR_NEGATIVE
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
                    and set(data) == {"scenario", "protect_replies"}
                    and isinstance(data["protect_replies"], bool)
                ):
                    ok = desk.select(
                        text(data["scenario"]),
                        protect_replies=data["protect_replies"],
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
