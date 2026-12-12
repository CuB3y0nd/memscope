"""Run disposable Bash through direct rootless gVisor and cgroup v2."""

import json
import math
import os
import selectors
import shutil
import subprocess
import sys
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

_CLEANUP_SECONDS = 10.0
_POLL_SECONDS = 0.05
_GUARDIAN = Path(__file__).with_name("_guardian.py")
_GUARDIAN_ENV = {"LC_ALL": "C", "PATH": "/usr/local/bin:/usr/bin:/bin"}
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


_GUARDIAN_ERRORS: dict[str, ErrorCode] = {
    "unavailable": "unavailable",
    "timed_out": "timed_out",
    "cancelled": "cancelled",
    "cleanup_failed": "cleanup_failed",
}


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
    filesystem, and an already delegated cgroup v2 subtree with its CPU,
    memory, and PID controllers enabled. A trusted child owns each attempt's
    cgroup and cleans it even if the Worker exits abruptly. Tool callers can
    supply only script text and their remaining budget.
    """

    def __init__(self, runsc: Path, rootfs: Path, cgroup_root: Path) -> None:
        """Bind a tool executor to its approved runtime and root filesystem."""
        if (
            not runsc.is_absolute()
            or not rootfs.is_absolute()
            or not cgroup_root.is_absolute()
        ):
            raise ValueError(
                "Sandbox requires absolute runtime, rootfs and cgroup paths"
            )
        self._runsc = runsc.resolve()
        self._rootfs = rootfs.resolve()
        self._cgroup_root = cgroup_root.resolve()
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
            if not self._rootfs.is_dir() or not os.access(self._runsc, os.X_OK):
                raise SandboxError(
                    "unavailable",
                    "Approved Sandbox runtime or rootfs is unavailable",
                )
            local = Path(mkdtemp(prefix="memscope-sandbox-"))
            try:
                run = _Execution(
                    local, self._runsc, self._rootfs, self._cgroup_root
                )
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


class _Execution:
    """Own the Worker side of the Sandbox launch and lifetime pipe."""

    def __init__(
        self, directory: Path, runsc: Path, rootfs: Path, cgroup_root: Path
    ) -> None:
        self._directory = directory
        self._name = f"memscope-sandbox-{uuid4().hex}"
        self._group = cgroup_root / self._name
        self._command = [
            sys.executable,
            "-IS",
            str(_GUARDIAN),
            "supervise",
            str(cgroup_root),
            str(directory),
            str(runsc),
            self._name,
        ]
        (directory / "config.json").write_text(
            json.dumps(_specification(rootfs)), encoding="utf-8"
        )

    def execute(
        self, script: bytes, deadline: float, cancel: Event | None
    ) -> SandboxResult:
        """Supervise one lifetime and collect exact output after teardown."""
        _remaining(deadline, cancel)
        reader, writer = os.pipe()
        try:
            try:
                process = subprocess.Popen(
                    [*self._command, str(deadline), str(reader)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    pass_fds=(reader,),
                    start_new_session=True,
                    env=_GUARDIAN_ENV,
                )
            except OSError as error:
                raise SandboxError(
                    "unavailable", "Sandbox guardian could not launch"
                ) from error
            finally:
                os.close(reader)
            try:
                return self._collect(process, script, deadline, cancel)
            finally:
                self._check_cleanup(process, writer)
        finally:
            os.close(writer)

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
                if not ready and (self._directory / "ready").is_file():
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
        status = self._outcome(process)
        if isinstance(status, str):
            code = _GUARDIAN_ERRORS[status]
            raise SandboxError(code, f"Sandbox execution reported {code}")
        if not ready or pending:
            raise SandboxError(
                "unavailable", "Sandbox did not complete execution"
            )
        if 0 in output or 0 in errors:
            raise SandboxError(
                "rejected", "Sandbox output must be NUL-free text"
            )
        try:
            return SandboxResult(status, output.decode(), errors.decode())
        except UnicodeDecodeError as error:
            raise SandboxError(
                "rejected", "Sandbox output must be UTF-8"
            ) from error

    def _outcome(self, process: subprocess.Popen[bytes]) -> int | str:
        """Read the guardian verdict, separate from untrusted guest streams."""
        if process.returncode == 0:
            try:
                outcome = json.loads((self._directory / "outcome").read_text())
                if type(outcome) is dict:
                    status = outcome.get("exit_code")
                    if outcome.keys() == {"exit_code"} and type(status) is int:
                        if 0 <= status <= 255:
                            return status
                    code = outcome.get("code")
                    if outcome.keys() == {"code"} and type(code) is str:
                        if code in _GUARDIAN_ERRORS:
                            return code
            except OSError, ValueError:
                pass
        raise self._cleanup_failure()

    def _cleanup_failure(self) -> SandboxError:
        """Identify potentially retained runtime state for the operator."""
        return SandboxError(
            "cleanup_failed",
            f"Sandbox cleanup could not be confirmed for {self._group}. "
            f"Runtime state is retained at {self._directory}",
        )

    def _check_cleanup(
        self, process: subprocess.Popen[bytes], writer: int
    ) -> None:
        """Cancel pending work and wait for positive teardown evidence."""
        try:
            if process.poll() is None:
                try:
                    os.write(writer, b"\1")
                except BrokenPipeError:
                    pass
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
            process.wait(timeout=_CLEANUP_SECONDS)
            if self._outcome(process) == "cleanup_failed":
                raise self._cleanup_failure()
        except (OSError, subprocess.TimeoutExpired) as error:
            raise self._cleanup_failure() from error


def _remaining(deadline: float, cancel: Event | None = None) -> float:
    """Return remaining wall time or raise an interruption category."""
    if cancel is not None and cancel.is_set():
        raise SandboxError("cancelled", "Sandbox call was cancelled")
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise SandboxError("timed_out", "Sandbox deadline elapsed")
    return remaining
