"""Run disposable Bash through direct rootless gVisor and cgroup v2."""

import json
import math
import os
import selectors
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp
from threading import BoundedSemaphore, Event
from time import monotonic
from typing import Literal
from uuid import uuid4

MAX_SCRIPT_BYTES = 8 * 1024
MAX_OUTPUT_BYTES = 8 * 1024
MAX_TIMEOUT_SECONDS = 30.0

_ADMIN_TIMEOUT = 3.0
_POLL_SECONDS = 0.05
_CGROUP_ROOT = Path("/sys/fs/cgroup")
_MEMORY_BYTES = 1024 * 1024 * 1024
_TASKS = 64
_READY = "compute-ready\n"


type ErrorCode = Literal[
    "unavailable",
    "timed_out",
    "cancelled",
    "rejected",
    "busy",
    "output_limit",
    "cleanup_failed",
]


class SandboxError(RuntimeError):
    """Describe a failure at the host execution boundary."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        """Keep a stable category alongside host-side diagnostics."""
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class SandboxResult:
    """One observed Bash exit and its exact bounded UTF-8 output streams."""

    exit_code: int
    stdout: str
    stderr: str


class Sandbox:
    """A trusted local executor for one concurrent compute call.

    The operator supplies the approved gVisor binary and trusted Bash root
    filesystem. A local systemd user manager owns each attempt's cgroup.
    Tool callers can supply only script text and their remaining budget.
    """

    def __init__(self, runsc: Path, rootfs: Path) -> None:
        """Bind a tool executor to its approved runtime and root filesystem."""
        if (
            not runsc.is_absolute()
            or not rootfs.is_absolute()
            or rootfs == Path("/")
        ):
            raise ValueError(
                "Sandbox requires absolute runtime and rootfs paths"
            )
        self._runsc = runsc.resolve()
        self._rootfs = rootfs.resolve()
        if self._rootfs == Path("/"):
            raise ValueError("Sandbox rootfs cannot be the host root")
        self._slot = BoundedSemaphore()
        self._cleanup_unconfirmed = Event()

    def check_available(self) -> None:
        """Run a trusted canary through the same runtime before offering Bash."""
        result = self.run(
            'test "$(id -u)" = 65534 && test ! -w / && test -w /tmp '
            "&& printf 'compute-ready\\n'",
            5.0,
        )
        if result != SandboxResult(0, _READY, ""):
            raise SandboxError("unavailable", "Sandbox canary did not complete")

    def run(
        self, script: str, timeout: float, *, cancel: Event | None = None
    ) -> SandboxResult:
        """Execute one script under the remaining budget and verify teardown.

        Stdout and stderr share one size limit. Deadline, cancellation,
        invalid output and unconfirmed cleanup raise SandboxError. A
        verified nonzero Bash exit remains a result.
        """
        try:
            source = script.encode("utf-8")
        except UnicodeEncodeError as error:
            raise SandboxError("rejected", "Invalid script text") from error
        if (
            not source.strip()
            or len(source) > MAX_SCRIPT_BYTES
            or b"\0" in source
        ):
            raise SandboxError(
                "rejected", "Script is empty, invalid, or too large"
            )
        if not math.isfinite(timeout) or timeout <= 0:
            raise SandboxError("rejected", "Invalid Sandbox timeout")
        if not self._slot.acquire(blocking=False):
            raise SandboxError("busy", "Sandbox already has an active call")
        try:
            if self._cleanup_unconfirmed.is_set():
                raise SandboxError(
                    "cleanup_failed",
                    "An earlier Sandbox cleanup was not confirmed",
                )
            deadline = monotonic() + min(timeout, MAX_TIMEOUT_SECONDS)
            _remaining(deadline, cancel)
            manager = _UserManager.connect()
            if not self._rootfs.is_dir() or not os.access(self._runsc, os.X_OK):
                raise SandboxError(
                    "unavailable",
                    "Approved Sandbox runtime or rootfs is unavailable",
                )
            local = Path(mkdtemp(prefix="ms-", dir=manager.directory))
            try:
                run = _Execution(local, self._runsc, self._rootfs, manager)
                return run.execute(source, deadline, cancel)
            except SandboxError as error:
                if error.code == "cleanup_failed":
                    self._cleanup_unconfirmed.set()
                raise
            finally:
                if not self._cleanup_unconfirmed.is_set():
                    try:
                        shutil.rmtree(local)
                    except OSError as error:
                        self._cleanup_unconfirmed.set()
                        raise SandboxError(
                            "cleanup_failed",
                            f"Sandbox workspace could not be removed: {local}",
                        ) from error
        finally:
            self._slot.release()


def _specification(rootfs: Path) -> dict[str, object]:
    """Build the bounded OCI policy from trusted paths and fixed choices."""
    return {
        "ociVersion": "1.0.2",
        "root": {"path": str(rootfs), "readonly": True},
        "process": {
            "terminal": False,
            "user": {"uid": 65534, "gid": 65534},
            "args": ["/bin/bash", "--noprofile", "--norc", "-s"],
            "env": [
                "PATH=/usr/local/bin:/usr/bin:/bin",
                "HOME=/tmp",
                "LC_ALL=C",
            ],
            "cwd": "/tmp",
            "noNewPrivileges": True,
            "capabilities": {},
            "rlimits": [{"type": "RLIMIT_NPROC", "hard": 32, "soft": 32}],
        },
        "hostname": "sandbox",
        "mounts": [
            {"destination": "/proc", "type": "proc", "source": "proc"},
            {"destination": "/dev", "type": "tmpfs", "source": "tmpfs"},
            {
                "destination": "/sys",
                "type": "sysfs",
                "source": "sysfs",
                "options": ["nosuid", "noexec", "nodev", "ro"],
            },
            {
                "destination": "/tmp",
                "type": "tmpfs",
                "source": "tmpfs",
                "options": [
                    "nosuid",
                    "nodev",
                    "noexec",
                    "size=4m",
                    "mode=1777",
                ],
            },
        ],
        "linux": {
            "namespaces": [
                {"type": namespace}
                for namespace in ("pid", "network", "ipc", "uts", "mount")
            ]
        },
    }


@dataclass(frozen=True, slots=True)
class _UserManager:
    """The Worker account's own local systemd manager and client binaries."""

    directory: Path
    env: dict[str, str]
    start: str
    control: str

    @classmethod
    def connect(cls) -> _UserManager:
        """Bind the explicit local user bus without inherited proxy or bus settings."""
        directory = Path(os.environ.get("XDG_RUNTIME_DIR", ""))
        bus = directory / "bus"
        start, control = shutil.which("systemd-run"), shutil.which("systemctl")
        if (
            not directory.is_absolute()
            or not bus.is_socket()
            or start is None
            or control is None
        ):
            raise SandboxError(
                "unavailable", "Local systemd user manager is unavailable"
            )
        return cls(
            directory,
            {
                "XDG_RUNTIME_DIR": str(directory),
                "DBUS_SESSION_BUS_ADDRESS": f"unix:path={bus}",
                "LC_ALL": "C",
            },
            str(Path(start).resolve()),
            str(Path(control).resolve()),
        )

    def verify_limits(self, unit: str, deadline: float) -> None:
        """Read the service's actual controls before releasing the script."""
        group = _admin(
            [
                self.control,
                "--user",
                "show",
                "--value",
                "--property=ControlGroup",
                unit,
            ],
            self.env,
            deadline,
        )
        if group.returncode != 0 or not group.stdout.strip().startswith(b"/"):
            raise SandboxError("unavailable", "Sandbox cgroup is unavailable")
        try:
            cgroup = (
                _CGROUP_ROOT / group.stdout.decode().strip().lstrip("/")
            ).resolve()
            if not cgroup.is_relative_to(_CGROUP_ROOT) or cgroup.name != unit:
                raise ValueError(
                    "Sandbox cgroup does not belong to its service"
                )
            quota, period = (cgroup / "cpu.max").read_text().split()
            if int(quota) != int(period) or any(
                (cgroup / resource).read_text().strip() != limit
                for resource, limit in (
                    ("memory.max", str(_MEMORY_BYTES)),
                    ("memory.swap.max", "0"),
                    ("pids.max", str(_TASKS)),
                )
            ):
                raise ValueError("Unexpected controls")
        except (OSError, ValueError) as error:
            raise SandboxError(
                "unavailable", "Sandbox bounds were not enforced"
            ) from error

    def stop(self, unit: str, deadline: float) -> None:
        """Stop the service cgroup and require verified inactivity."""
        _admin(
            [self.control, "--user", "--no-ask-password", "stop", unit],
            self.env,
            deadline,
        )
        state = _admin(
            [
                self.control,
                "--user",
                "show",
                "--property=ActiveState",
                "--value",
                unit,
            ],
            self.env,
            deadline,
        )
        if state.stdout.strip() != b"inactive":
            raise SandboxError(
                "cleanup_failed", "Sandbox service remained after cleanup"
            )


class _Execution:
    """Own one transient unit, OCI bundle and gVisor state directory."""

    def __init__(
        self, directory: Path, runsc: Path, rootfs: Path, manager: _UserManager
    ) -> None:
        """Allocate private state with no script value in on-disk command metadata."""
        self._manager = manager
        self._name = f"memscope-sandbox-{uuid4().hex[:16]}"
        self._unit = f"{self._name}.service"
        self._pid_file = directory / "pid"
        self._directory = directory
        self._runtime = [
            str(runsc),
            f"--root={directory / 'state'}",
            "--rootless=true",
            "--network=none",
        ]
        (directory / "config.json").write_text(
            json.dumps(_specification(rootfs)), encoding="utf-8"
        )

    def execute(
        self, script: bytes, deadline: float, cancel: Event | None
    ) -> SandboxResult:
        """Launch the bounded attempt and return evidence only after cleanup."""
        seconds = _remaining(deadline, cancel)
        command = [
            self._manager.start,
            "--user",
            "--quiet",
            "--wait",
            "--pipe",
            "--collect",
            "--no-ask-password",
            "--service-type=exec",
            f"--unit={self._unit}",
            "--property=CPUQuota=100%",
            f"--property=MemoryMax={_MEMORY_BYTES}",
            "--property=MemorySwapMax=0",
            f"--property=TasksMax={_TASKS}",
            "--property=KillMode=control-group",
            "--property=TimeoutStopSec=1s",
            f"--property=RuntimeMaxSec={seconds + _POLL_SECONDS:.3f}s",
            "--",
            *self._runtime,
            "run",
            f"--bundle={self._directory}",
            f"--pid-file={self._pid_file}",
            self._name,
        ]
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=self._manager.env,
            )
        except OSError as error:
            raise SandboxError(
                "unavailable", "Sandbox service could not launch"
            ) from error
        try:
            return self._collect(process, script, deadline, cancel)
        finally:
            self._cleanup(process)

    def _collect(
        self,
        process: subprocess.Popen[bytes],
        script: bytes,
        deadline: float,
        cancel: Event | None,
    ) -> SandboxResult:
        """Withhold the script until actual limits are enforced, then stream IO."""
        assert (
            process.stdin is not None
            and process.stdout is not None
            and process.stderr is not None
        )
        output, errors = bytearray(), bytearray()
        pending = memoryview(script)
        os.set_blocking(process.stdin.fileno(), False)
        with selectors.DefaultSelector() as io:
            io.register(process.stdout, selectors.EVENT_READ, output)
            io.register(process.stderr, selectors.EVENT_READ, errors)
            ready = False
            while io.get_map() or process.poll() is None:
                wait = min(_POLL_SECONDS, _remaining(deadline, cancel))
                if not ready and self._pid_file.is_file():
                    self._manager.verify_limits(self._unit, deadline)
                    io.register(process.stdin, selectors.EVENT_WRITE)
                    ready = True
                for key, action in io.select(wait):
                    if action == selectors.EVENT_WRITE:
                        try:
                            pending = pending[os.write(key.fd, pending) :]
                        except BrokenPipeError:
                            raise SandboxError(
                                "unavailable",
                                "Sandbox stopped reading the script",
                            ) from None
                        except BlockingIOError:
                            continue
                        if not pending:
                            io.unregister(key.fileobj)
                            process.stdin.close()
                    else:
                        data = os.read(
                            key.fd,
                            MAX_OUTPUT_BYTES + 1 - len(output) - len(errors),
                        )
                        if not data:
                            io.unregister(key.fileobj)
                            continue
                        key.data.extend(data)
                        if len(output) + len(errors) > MAX_OUTPUT_BYTES:
                            raise SandboxError(
                                "output_limit", "Sandbox output limit exceeded"
                            )
            _remaining(deadline, cancel)
        if (
            not ready
            or pending
            or process.returncode is None
            or process.returncode < 0
        ):
            raise SandboxError(
                "unavailable", "Sandbox did not complete execution"
            )
        if 0 in output or 0 in errors:
            raise SandboxError(
                "rejected", "Sandbox output must be NUL-free text"
            )
        try:
            return SandboxResult(
                process.returncode, output.decode(), errors.decode()
            )
        except UnicodeDecodeError as error:
            raise SandboxError(
                "rejected", "Sandbox output must be UTF-8"
            ) from error

    def _cleanup(self, process: subprocess.Popen[bytes]) -> None:
        """Close script input, stop the cgroup and require an absent runsc state."""
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()
        try:
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=_ADMIN_TIMEOUT)
            finally:
                try:
                    self._manager.stop(self._unit, monotonic() + _ADMIN_TIMEOUT)
                finally:
                    self._verify_removed()
        except (OSError, subprocess.TimeoutExpired, SandboxError) as error:
            raise SandboxError(
                "cleanup_failed",
                f"Sandbox cleanup could not be confirmed for {self._unit}. "
                f"Runtime state is retained at {self._directory}",
            ) from error

    def _verify_removed(self) -> None:
        """Remove the container and verify the private runsc root is empty."""
        deadline = monotonic() + _ADMIN_TIMEOUT
        _admin(
            [*self._runtime, "delete", "--force", self._name],
            self._manager.env,
            deadline,
        )
        remaining = _admin(
            [*self._runtime, "list", "--quiet"], self._manager.env, deadline
        )
        if remaining.returncode != 0 or remaining.stdout.strip():
            raise SandboxError(
                "cleanup_failed", "gVisor state remained after cleanup"
            )


def _remaining(deadline: float, cancel: Event | None = None) -> float:
    """Return remaining wall time or raise an interruption category."""
    if cancel is not None and cancel.is_set():
        raise SandboxError("cancelled", "Sandbox call was cancelled")
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise SandboxError("timed_out", "Sandbox deadline elapsed")
    return remaining


def _admin(
    command: list[str], env: dict[str, str], deadline: float
) -> subprocess.CompletedProcess[bytes]:
    """Perform bounded reads and cleanup against trusted local tooling."""
    try:
        return subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=min(_ADMIN_TIMEOUT, _remaining(deadline)),
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise SandboxError(
            "timed_out", "Sandbox control operation timed out"
        ) from error
    except OSError as error:
        raise SandboxError(
            "unavailable", "Sandbox control operation could not start"
        ) from error
