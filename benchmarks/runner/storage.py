"""Own a disposable Compose Journal and reclaim interrupted demo projects."""

import fcntl
import hashlib
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from benchmarks.runner.image import ROOT

_PROJECT = re.compile(r"memscope-walkthrough-[0-9a-f]{12}")
_PROJECT_LABEL = "com.docker.compose.project"


class Storage:
    """Tie disposable PostgreSQL resources to one local demo process."""

    def __init__(self, environment: dict[str, str]) -> None:
        """Reserve a project identity and select a free loopback port."""
        self._active: tuple[Path, int] | None = None
        self._project = f"memscope-walkthrough-{secrets.token_hex(6)}"
        self._environment = environment
        # Rootless Docker's automatic port can already be in use on the host.
        with socket.socket() as host:
            host.bind(("127.0.0.1", 0))
            self._port = str(host.getsockname()[1])

    def _docker(
        self,
        *args: str,
        lease: int | None = None,
        settings: dict[str, str] | None = None,
    ) -> str:
        return subprocess.run(
            ["docker", *args],
            env=self._environment | (settings or {}),
            # Terminal signals belong to the launcher. Keep the lease held
            # by Docker if the launcher is killed during resource creation.
            start_new_session=True,
            pass_fds=() if lease is None else (lease,),
            text=True,
            stdout=subprocess.PIPE,
            check=True,
            timeout=120,
        ).stdout.strip()

    def _compose(self, marker: Path, *args: str, lease: int) -> str:
        return self._docker(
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
            marker.name,
            *args,
            lease=lease,
            settings={
                "MEMSCOPE_POSTGRES_PASSWORD_FILE": str(marker),
                "MEMSCOPE_POSTGRES_PORT": self._port,
            },
        )

    def _registry(self) -> Path:
        state = Path(
            os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
        )
        engine = self._docker("info", "--format", "{{.ID}}")
        if not engine:
            raise RuntimeError("Docker did not report an engine ID")
        registry = (
            state
            / "memscope"
            / "demo-storage"
            / hashlib.sha256(engine.encode()).hexdigest()
        )
        registry.mkdir(parents=True, exist_ok=True, mode=0o700)
        return registry

    def _dispose(self, marker: Path, lease: int) -> None:
        """Keep the recovery record until Docker confirms all resources are gone."""
        project = marker.name
        try:
            self._compose(
                marker, "down", "--volumes", "--remove-orphans", lease=lease
            )
            scope = f"label={_PROJECT_LABEL}={project}"
            for args in (("ps", "--all"), ("network", "ls"), ("volume", "ls")):
                if self._docker(
                    *args, "--quiet", "--filter", scope, lease=lease
                ):
                    raise RuntimeError(
                        "Docker still reports resources for this demo"
                    )
            if marker.is_dir():
                marker.rmdir()
            else:
                marker.unlink(missing_ok=True)
        except OSError, RuntimeError, subprocess.SubprocessError:
            logging.exception("Could not clean up demo storage for %s", project)
            print(
                f"Could not finish Docker cleanup for {project}. "
                "The next demo launch will retry.",
                file=sys.stderr,
            )

    def _recover(self, registry: Path) -> None:
        """Reclaim recorded projects whose owner no longer holds their lease."""
        for marker in registry.iterdir():
            if not _PROJECT.fullmatch(marker.name):
                continue
            if marker.is_dir():
                with NamedTemporaryFile(dir=registry) as lease:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    self._dispose(marker, lease.fileno())
                continue
            try:
                with marker.open("rb") as lease:
                    try:
                        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        continue
                    if marker.exists():
                        self._dispose(marker, lease.fileno())
            except FileNotFoundError:
                # Another launcher finished cleanup before we opened this lease.
                continue

    @contextmanager
    def start(self) -> Iterator[str]:
        """Start PostgreSQL and yield the authorized loopback connection prefix."""
        registry = self._registry()
        self._recover(registry)
        marker = registry / self._project
        password = secrets.token_hex(24)
        with NamedTemporaryFile(dir=registry, delete=False) as lease:
            staging = Path(lease.name)
            descriptor = lease.fileno()
            try:
                fcntl.flock(lease, fcntl.LOCK_EX)
                lease.write(password.encode())
                lease.flush()
                # Publish the locked password file before creating any resources.
                os.link(staging, marker)
            finally:
                staging.unlink(missing_ok=True)

            try:
                self._compose(
                    marker,
                    "up",
                    "--detach",
                    "--wait",
                    "--wait-timeout",
                    "60",
                    "postgres",
                    lease=descriptor,
                )
                address = self._compose(
                    marker, "port", "postgres", "5432", lease=descriptor
                )
                self._active = marker, descriptor
                yield f"postgresql://memscope:{password}@{address}"
            finally:
                self._active = None
                self._dispose(marker, descriptor)

    def create_database(self, name: str) -> None:
        """Create an isolated Journal inside this demo's PostgreSQL container."""
        if self._active is None:
            raise RuntimeError("Start demo storage before creating a Journal")
        marker, lease = self._active
        self._compose(
            marker,
            "exec",
            "-T",
            "postgres",
            "createdb",
            "-U",
            "memscope",
            name,
            lease=lease,
        )
