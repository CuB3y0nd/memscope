"""Own disposable storage and loopback services for the local Mem0 deployment."""

import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from benchmark_agent.model.inventory import verify_models
from httpx import Client
from memscope import MemScope
from memscope_runner.fields import record, text
from memscope_runner.worker import WORKER, read, save_private
from memscope_runner.workflow import Stopped

from benchmarks.runner.image import ROOT
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.qdrant import COLLECTION

MODEL_PORT = int(os.environ.get("MEMSCOPE_MODEL_PORT", "8080"))
if not 0 < MODEL_PORT <= 65535:
    raise ValueError("MEMSCOPE_MODEL_PORT must be between 1 and 65535")
_AGENT = ROOT / "examples/benchmark-agent"
_CAPTURE = "memscope-capture.json"
_NATIVE_REGISTRATION = "memscope-native-write.json"


def _available(port: int) -> bool:
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


def _environment() -> dict[str, str]:
    """Keep ambient application, billing and service grants out of the example."""
    return {
        key: os.environ[key]
        for key in (
            "PATH",
            "HOME",
            "PYTHONPATH",
            "MEM0_TELEMETRY",
            "MEMSCOPE_WORKER",
            "MEMSCOPE_MODEL_PORT",
            "OPENAI_AGENTS_DISABLE_TRACING",
            "XDG_RUNTIME_DIR",
            "DOCKER_HOST",
        )
        if key in os.environ
    }


@contextmanager
def process(
    directory: Path, name: str, arguments: list[str], env: dict[str, str]
) -> Iterator[subprocess.Popen[bytes]]:
    """Reap only a process group started here, including on cancellation."""
    path = directory / f"{name}.log"
    with path.open("xb") as log:
        child = subprocess.Popen(
            arguments,
            cwd=directory,
            env=env,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        yield child
    finally:
        if child.stdin:
            with suppress(BrokenPipeError):
                child.stdin.close()
        if child.poll() is None:
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGINT)
            try:
                child.wait(timeout=12)
            except subprocess.TimeoutExpired:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()


def _ready(child: subprocess.Popen[bytes], path: Path) -> Iterator[None]:
    until = time.monotonic() + 90
    while time.monotonic() < until and child.poll() is None:
        yield
        time.sleep(0.1)
    raise RuntimeError(f"Service did not start. Inspect {path}")


@dataclass(frozen=True)
class Journal:
    """Isolate SDK observation, private reads and owner actions for one run."""

    directory: Path
    url: str
    read_token: str = field(repr=False)
    database: str = field(repr=False)

    @property
    def capture(self) -> Path:
        """Location of the local source registration. Never mounted in the guest."""
        return self.directory / _CAPTURE

    @property
    def native_registration(self) -> Path:
        """The owner-scoped lifecycle record shared by HTTP and private MCP."""
        return self.directory / _NATIVE_REGISTRATION

    @property
    def attempt(self) -> AttemptJournal:
        """Pass only the SDK and observer credentials for this isolated run."""
        return AttemptJournal(self.url, self.read_token, read(self.capture))

    def api(
        self, route: str, data: dict[str, object] | None = None
    ) -> dict[str, object]:
        """Query or configure this Journal over the same operator API as the UI."""
        with Client(
            base_url=f"{self.url}/v1/",
            trust_env=False,
            timeout=8,
            headers={"Authorization": f"Bearer {self.read_token}"},
        ) as client:
            response = (
                client.get(route)
                if data is None
                else client.post(route, json=data)
            )
            response.raise_for_status()
            payload = response.json()
            if payload is None:
                raise Stopped("The requested evidence is unavailable.")
            return record(payload)

    @contextmanager
    def owner(self) -> Iterator[None]:
        """Bind the owner's private pipe only during the current serial operation."""
        previous = os.environ.get("DATABASE_URL")
        # The native model clients are hard-bound to loopback. They must not
        # construct a proxy client from the Codex account's network settings.
        proxies = {
            k: v
            for k, v in os.environ.items()
            if k.lower() in ("http_proxy", "https_proxy", "all_proxy")
        }
        for key in proxies:
            del os.environ[key]
        os.environ["DATABASE_URL"] = self.database
        try:
            yield
        finally:
            os.environ.update(proxies)
            if previous is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = previous

    def connect(self) -> None:
        """Exercise the public SDK handshake without fabricating a task."""
        sdk = MemScope(
            url=self.url, token=text(record(read(self.capture)["sdk"])["token"])
        )
        try:
            if not sdk.wait_until_ready(8):
                raise RuntimeError("The SDK could not verify this registration")
        finally:
            sdk.finish()

    def environment(self) -> dict[str, str]:
        """Authorize the local owner, who supplies only an SDK grant to guests."""
        return {
            **_environment(),
            "MEM0_DIR": str(self.directory / "mem0"),
            "MEMSCOPE_URL": self.url,
            "MEMSCOPE_READ_TOKEN": self.read_token,
            "MEMSCOPE_MODEL_URL": f"http://127.0.0.1:{MODEL_PORT}/v1",
            "DATABASE_URL": self.database,
        }


class Deployment:
    """Start a fresh, independently authorized Journal for each experiment arm."""

    def __init__(self, directory: Path, resources: ExitStack) -> None:
        """Allocate a unique project name before starting any services."""
        self.directory = directory
        self.resources = resources
        self.project = f"memscope-walkthrough-{secrets.token_hex(6)}"
        self.password = directory / "postgres-password"
        # An automatic port in the rootless Docker namespace may already be
        # occupied on the host. Ask the host kernel for a loopback port first.
        with socket.socket() as host:
            host.bind(("127.0.0.1", 0))
            self.database_port = str(host.getsockname()[1])

    def _compose(self, *args: str) -> str:
        return subprocess.run(
            [
                "docker",
                "compose",
                "--progress",
                "quiet",
                "--env-file",
                "/dev/null",
                "--project-directory",
                str(ROOT),
                "--file",
                str(ROOT / "deploy/compose.yaml"),
                "--project-name",
                self.project,
                *args,
            ],
            env={
                **_environment(),
                "MEMSCOPE_POSTGRES_PASSWORD_FILE": str(self.password),
                "MEMSCOPE_POSTGRES_PORT": self.database_port,
            },
            text=True,
            stdout=subprocess.PIPE,
            check=True,
            timeout=120,
        ).stdout.strip()

    def start(self) -> Journal:
        """Reserve one UI and launch a private PostgreSQL database and model router."""
        if not _available(5700):
            raise RuntimeError(
                "Port 5700 is busy. Stop the current Workbench first."
            )
        if _available(MODEL_PORT):
            child = self.resources.enter_context(
                process(
                    self.directory,
                    "models",
                    [
                        sys.executable,
                        str(_AGENT / "tools/serve_models.py"),
                        "--port",
                        str(MODEL_PORT),
                    ],
                    _environment(),
                )
            )
            for _ in _ready(child, self.directory / "models.log"):
                if not _available(MODEL_PORT):
                    break
        verify_models(f"http://127.0.0.1:{MODEL_PORT}/v1")
        self.start_storage()
        return self.journal("intake", workbench=True, port=5700)

    def start_storage(self) -> None:
        """Allocate isolated Journal storage for one study or walkthrough."""
        self.password.write_text(secrets.token_hex(24))
        self.resources.callback(self.password.unlink, missing_ok=True)
        self.resources.callback(self._compose, "down", "--volumes")
        self._compose(
            "up", "--detach", "--wait", "--wait-timeout", "60", "postgres"
        )
        self.address = self._compose("port", "postgres", "5432")

    def journal(
        self, name: str, *, workbench: bool = False, port: int = 0
    ) -> Journal:
        """Issue distinct grants for a new database. Only the origin serves UI files."""
        folder = self.directory / name
        folder.mkdir()
        (folder / "mem0").mkdir()
        self._compose(
            "exec", "-T", "postgres", "createdb", "-U", "memscope", name
        )
        capture = folder / _CAPTURE
        registration = folder / _NATIVE_REGISTRATION
        if workbench:
            save_private(
                registration,
                {
                    "native_scope": COLLECTION,
                    "scope_lifecycle": str(uuid4()),
                },
            )
            self.resources.callback(registration.unlink, missing_ok=True)
        subprocess.run(
            [
                sys.executable,
                str(_AGENT / "tools/provision_capture.py"),
                str(capture),
                name,
                "--complete-context-mapping",
                *(["--protected-revisions"] if workbench else []),
            ],
            env={
                **_environment(),
                "MEMSCOPE_SDK_TOKEN": secrets.token_urlsafe(32),
            },
            check=True,
        )
        self.resources.callback(capture.unlink, missing_ok=True)
        token = secrets.token_urlsafe(32)
        database = f"postgresql://memscope:{self.password.read_text()}@{self.address}/{name}"
        web = Path(self.resources.enter_context(TemporaryDirectory(dir=folder)))
        if workbench:
            # A rebuild of web/dist must not replace assets during a review.
            subprocess.run(
                [
                    "pnpm",
                    "--dir",
                    "web",
                    "build",
                    "--outDir",
                    str(web),
                    "--emptyOutDir",
                ],
                cwd=ROOT,
                stdout=subprocess.DEVNULL,
                timeout=180,
                check=True,
            )
        child = self.resources.enter_context(
            process(
                folder,
                "journal",
                [
                    str(WORKER.with_name("memscope-server")),
                    "--listen",
                    f"127.0.0.1:{port}",
                    "--web-dir",
                    str(web),
                    *(
                        [
                            "--allow-repair-decisions",
                            "--native-write-registration",
                            str(registration),
                        ]
                        if workbench
                        else []
                    ),
                ],
                {
                    "PATH": os.environ["PATH"],
                    "DATABASE_URL": database,
                    "MEMSCOPE_READ_TOKEN": token,
                },
            )
        )
        log = folder / "journal.log"
        for _ in _ready(child, log):
            # A concurrent read can see the address before its port is written.
            for line in log.read_text().splitlines(keepends=True):
                if line.endswith("\n") and line.startswith(
                    "MemScope listening on http://127.0.0.1:"
                ):
                    return Journal(folder, line.split()[-1], token, database)
        raise RuntimeError("No Journal listener")
