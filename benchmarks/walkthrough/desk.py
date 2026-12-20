"""Serve a private loopback view of the fictional application, outside MemScope."""

import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import urlencode, urljoin

from markdown_it import MarkdownIt

from benchmarks.inputs.json_fields import items, record, text
from benchmarks.repair import SCENARIOS
from benchmarks.runner.image import ROOT
from benchmarks.walkthrough.runtime import read

_ASSETS = {
    "/": ("index.html", "text/html"),
    "/desk.js": ("desk.js", "text/javascript"),
    "/findings.js": ("findings.js", "text/javascript"),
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
        self._conversation = "Waiting to start"
        self._conversation_done = False
        self._monitor = "Waiting for captured writes"
        self._complete = False
        self._findings: dict[str, dict[str, object]] = {}
        self._runs: dict[str, object] = {}
        self._saved: dict[str, object] = {}
        self._through = 0
        self._error: str | None = None

    def select(self, name: str) -> bool:
        """Lock the scenario before any SDK activity or change in the allowance."""
        with self._lock:
            if self.ready.is_set() or name not in SCENARIOS:
                return False
            self.name = name
            self._conversation = "Preparing the conversation"
            self.ready.set()
            return True

    def progress(self, stage: str, message: str) -> None:
        """Keep capture status separate from checks and per-finding work."""
        with self._lock:
            if stage == "screen":
                self._monitor = message
            elif stage == "stopped":
                self._error = message
                if not self._conversation_done:
                    self._conversation = "Replay interrupted"
                if not self._complete:
                    self._monitor = "Background checks paused"
            else:
                self._conversation = message
                self._conversation_done = stage == "conversation_done"
        print(message, flush=True)

    def update(self, key: str, values: dict[str, object]) -> None:
        """Accept supervisor state only. The desk never accepts a finding decision."""
        with self._lock:
            if key == "capture":
                through = int(text(values["through"]))
                if through >= self._through:
                    self._runs = record(values["runs"])
                    self._saved = record(values["saved"])
                    self._through = through
            elif key == "check":
                self._complete = values["complete"] is True
                self._monitor = (
                    "Source checks complete"
                    if self._complete
                    else "Waiting for more writes"
                )
            else:
                self._findings.setdefault(key, {}).update(
                    {
                        field: values[field]
                        for field in (
                            "summary",
                            "stage",
                            "reference",
                            "session",
                        )
                        if field in values
                    }
                )
        if key not in ("capture", "check") and "message" in values:
            print(values["message"], flush=True)

    def _link(self, destination: str, **query: str) -> str:
        return urljoin(self.workbench, destination) + "?" + urlencode(query)

    def snapshot(self) -> dict[str, object]:
        """Show conversation and per-finding state with authorized navigation."""
        with self._lock:
            result: dict[str, object] = {
                "workbench": self.workbench,
                "scenario": self.name,
                "conversation": self._conversation,
                "conversation_done": self._conversation_done,
                "monitor": self._monitor,
                "checks_complete": self._complete,
                "error": self._error,
            }
            findings = {key: row.copy() for key, row in self._findings.items()}
            runs = self._runs.copy()
            saved = self._saved.copy()
        if not result["scenario"]:
            result["choices"] = {
                key: text(read(path)["title"]).split(" · ")[0]
                for key, path in SCENARIOS.items()
            }
        transcript = self.directory / "conversation.jsonl"
        turns: list[dict[str, object]] = []
        if transcript.exists():
            for line in transcript.read_bytes().split(b"\n")[:-1]:
                turn = record(json.loads(line))
                session = turn.pop("session", None)
                if turn["role"] == "agent" and turn.get("operation") == "task":
                    turn["answer_html"] = render_answer(text(turn["text"]))
                if (
                    turn["role"] == "agent"
                    and isinstance(session, str)
                    and session in saved
                    and turn.get("operation") == "save_note"
                ):
                    links = []
                    for value in items(saved[session]):
                        write_ref = record(value)
                        links.append(
                            self._link(
                                "/traces",
                                trace="memory",
                                observation=text(write_ref["id"]),
                                observationSource=text(write_ref["source"]),
                            )
                        )
                    turn["memories"] = links
                if (
                    turn["role"] == "agent"
                    and isinstance(session, str)
                    and session in runs
                    and turn.get("operation") == "task"
                ):
                    turn["timeline"] = self._link(
                        "/traces",
                        trace="tasks",
                        kind="run",
                        **{
                            key: text(val)
                            for key, val in record(runs[session]).items()
                        },
                    )
                if turn["role"] == "operator":
                    for row in findings.values():
                        if session == row.get("session"):
                            row["source_turn"] = len(turns)
                turns.append(turn)
        result["turns"] = turns
        for row in findings.values():
            row.pop("session", None)
            reference = text(row.pop("reference"))
            row["summary_url"] = self._link("/findings", finding=reference)
        result["findings"] = findings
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
            """Accept only one of the installed full-shift scenarios."""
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
