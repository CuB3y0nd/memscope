"""Serve a private loopback view of the fictional application, outside MemScope."""

import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import urlencode

from benchmarks.inputs.json_fields import record, text
from benchmarks.repair import SCENARIOS
from benchmarks.walkthrough.runtime import read

_ASSETS = {
    "/": ("index.html", "text/html"),
    "/desk.js": ("desk.js", "text/javascript"),
    "/desk.css": ("desk.css", "text/css"),
}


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
        self.controlled = True
        self._stage = "ready"
        self._stopped_at: str | None = None
        self._message = ""

    def select(self, name: str, controlled: bool) -> bool:
        """Lock the scenario before any SDK activity or change in the allowance."""
        with self._lock:
            if self.ready.is_set() or name not in SCENARIOS:
                return False
            self.name = name
            self.controlled = controlled
            self._stage = "starting"
            self._message = "Preparing the operations desk"
            self.ready.set()
            return True

    def progress(self, stage: str, message: str) -> None:
        """Report only stages reached by the actual driver or application."""
        with self._lock:
            if stage == "stopped":
                self._stopped_at = self._stage
            self._stage = stage
            self._message = message
        print(message, flush=True)

    def snapshot(self) -> dict[str, object]:
        """Show observed turns and authorized navigation, never unpublished answers."""
        with self._lock:
            result: dict[str, object] = {
                "workbench": self.workbench,
                "scenario": self.name,
                "controlled": self.controlled,
                "stage": self._stage,
                "stopped_at": self._stopped_at,
                "message": self._message,
            }
        if not result["scenario"]:
            result["choices"] = {
                key: text(read(path)["title"]).split(" · ")[0]
                for key, path in SCENARIOS.items()
            }
        transcript = self.directory / "conversation.jsonl"
        if transcript.exists():
            lines = transcript.read_bytes().split(b"\n")[:-1]
            turns = [record(json.loads(line)) for line in lines]
            # This shift gives each save one session. Expose its position
            # only after an authorized read confirms the finding and source.
            visibility = self.directory / "visibility.json"
            source = (
                text(read(visibility)["source_session"])
                if visibility.exists()
                else None
            )
            positions = []
            for index, turn in enumerate(turns):
                session = turn.pop("session", None)
                if source and session == source and turn["role"] == "operator":
                    positions.append(index)
            if len(positions) == 1:
                result["source_turn"] = positions[0]
            result["turns"] = turns
        finding = self.directory / "finding.json"
        if finding.is_file():
            row = read(finding)
            for view in ("summary", "verification"):
                if (
                    view == "verification"
                    and not (self.directory / "pair/publication.json").exists()
                ):
                    continue
                result[view] = (
                    self.workbench
                    + "?"
                    + urlencode(
                        {
                            "view": view,
                            "finding": f"{row['id']}/{row['revision']}",
                        }
                    )
                )
        coverage = self.directory / "coverage.json"
        if coverage.exists():
            report = read(coverage)
            result["coverage"] = {
                key: report[key]
                for key in ("writes", "sent", "excluded", "unknown")
            }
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
            """Accept only one of the installed scenarios, with an explicit source mode."""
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
                if set(data) != {"scenario", "controlled"} or not isinstance(
                    data["controlled"], bool
                ):
                    return self._send(400)
                ok = desk.select(text(data["scenario"]), data["controlled"])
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
