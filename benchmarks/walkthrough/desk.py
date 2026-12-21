"""Serve a private loopback view of the application transcript, outside MemScope."""

import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Literal

from markdown_it import MarkdownIt
from memscope_runner.fields import record, text

from benchmarks.runner.image import ROOT
from benchmarks.walkthrough.traffic import sources

_ASSETS = {
    "/": ("index.html", "text/html"),
    "/desk.js": ("desk.js", "text/javascript"),
    "/desk.css": ("desk.css", "text/css"),
}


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
        self._state = "idle"
        self._sources = sources()

    def select(self, name: str) -> bool:
        """Lock one installed input before granting any application work."""
        with self._lock:
            if self.ready.is_set() or name not in self._sources:
                return False
            self.name = name
            self._state = "running"
            self.ready.set()
            return True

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
        result: dict[str, object] = {
            "workbench": self.workbench,
            "state": "interrupted" if state == "answer_limit" else state,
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
        turns = []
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
                    else:
                        turns.append({"role": role, "text": body})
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
            """Accept only one of the installed inputs."""
            if (
                not self._allowed()
                or self.path != "/start"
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
                if set(data) != {"scenario"}:
                    return self._send(400)
                ok = desk.select(text(data["scenario"]))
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
