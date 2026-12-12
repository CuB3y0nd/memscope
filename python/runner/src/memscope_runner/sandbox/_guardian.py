"""Own a Sandbox cgroup and outlive the calling Worker until cleanup."""

import json
import os
import re
import select
import shutil
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep

_POLL_SECONDS = 0.02
_CLEANUP_SECONDS = 3.0
_CONTROLLERS = {"cpu", "memory", "pids"}
_LIMITS = {
    "cpu.max": "100000 100000",
    "memory.max": "1073741824",
    "memory.swap.max": "0",
    "pids.max": "64",
}


def _unescape_mount(value: str) -> str:
    """Decode the kernel's octal escaping in mountinfo paths."""
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), value)


def _verify_delegation(root: Path) -> None:
    """Require the approved path to belong to the live cgroup v2 filesystem."""
    mounts: dict[Path, str] = {}
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        fields, backend = line.split(" - ", 1)
        mount = Path(_unescape_mount(fields.split()[4]))
        if root.is_relative_to(mount):
            mounts[mount] = backend.split()[0]
    mount = max(mounts, key=lambda item: len(item.parts), default=Path("/"))
    if mounts.get(mount) != "cgroup2" or os.geteuid() == 0:
        raise ValueError(
            "Expected a delegated cgroup v2 path and non-root Worker"
        )
    enabled = set((root / "cgroup.subtree_control").read_text().split())
    if not _CONTROLLERS <= enabled:
        raise ValueError("Delegation must enable cpu, memory and pids")


def _verify_limits(group: Path) -> None:
    """Require exact configured limits before releasing the command."""
    for name, value in _LIMITS.items():
        if (group / name).read_text().strip() != value:
            raise ValueError("Sandbox bounds were not enforced")
    if not os.access(group / "cgroup.kill", os.W_OK):
        raise PermissionError("Sandbox cgroup cannot be killed")


def _enter(group: Path, runtime: list[str]) -> None:
    """Place this trusted child before it can start gVisor or any descendants."""
    (group / "cgroup.procs").write_text("0\n", encoding="ascii")
    if str(os.getpid()) not in (group / "cgroup.procs").read_text().split():
        raise ValueError("Sandbox launcher is outside its cgroup")
    os.execv(runtime[0], runtime)


def _worker_status(worker: int) -> bytes | None:
    """Distinguish an explicit cancellation byte from an abrupt Worker exit."""
    try:
        return os.read(worker, 1)
    except BlockingIOError:
        return None


def _run(
    group: Path,
    runtime: list[str],
    workspace: Path,
    name: str,
    deadline: float,
    worker: int,
) -> dict[str, str | int]:
    """Launch only into the limited leaf, and supervise until exit or loss."""
    for limit, value in _LIMITS.items():
        (group / limit).write_text(value + "\n", encoding="ascii")
    _verify_limits(group)
    # Exercise the actual control before starting any descendant. A writable
    # cgroup.kill alone does not prove that the kernel will accept the write.
    (group / "cgroup.kill").write_text("1\n", encoding="ascii")
    if _worker_status(worker) is not None:
        return {"code": "cancelled"}

    pid_file = workspace / "pid"
    argv = [
        *runtime,
        "run",
        f"--bundle={workspace}",
        f"--pid-file={pid_file}",
        name,
    ]
    launcher = subprocess.Popen(
        [sys.executable, "-IS", __file__, "enter", str(group), *argv]
    )
    ready = False
    try:
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0:
                return {"code": "timed_out"}
            if (
                select.select([worker], [], [], min(remaining, _POLL_SECONDS))[
                    0
                ]
                and _worker_status(worker) is not None
            ):
                return {"code": "cancelled"}
            if not ready and pid_file.exists():
                pid = pid_file.read_text().strip()
                if pid.isdecimal():
                    if pid not in (group / "cgroup.procs").read_text().split():
                        raise ValueError(
                            "gVisor started outside its Sandbox cgroup"
                        )
                    _verify_limits(group)
                    (workspace / "ready").touch()
                    ready = True
            if (status := launcher.poll()) is not None:
                if ready and status >= 0:
                    return {"exit_code": status}
                return {"code": "unavailable"}
    finally:
        # Reap or stop the direct child before killing remaining descendants.
        # This also covers a child that has not moved into the cgroup yet.
        if launcher.poll() is None:
            launcher.kill()
        launcher.wait(timeout=_CLEANUP_SECONDS)


def _remove_group(group: Path) -> None:
    """Kill the whole cgroup and verify there are no remaining descendants."""
    if "populated 0" not in (group / "cgroup.events").read_text().splitlines():
        (group / "cgroup.kill").write_text("1\n", encoding="ascii")
    deadline = monotonic() + _CLEANUP_SECONDS
    while (
        "populated 0" not in (group / "cgroup.events").read_text().splitlines()
    ):
        if monotonic() >= deadline:
            raise TimeoutError("Sandbox cgroup is still populated")
        sleep(_POLL_SECONDS)
    group.rmdir()


def _remove_runtime(runtime: list[str], name: str) -> None:
    """Remove and verify the private gVisor state after stopping descendants."""
    deadline = monotonic() + _CLEANUP_SECONDS
    subprocess.run(
        [*runtime, "delete", "--force", name],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=max(0.01, deadline - monotonic()),
        check=False,
    )
    remaining = subprocess.run(
        [*runtime, "list", "--quiet"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=max(0.01, deadline - monotonic()),
        check=False,
    )
    if remaining.returncode != 0 or remaining.stdout.strip():
        raise ValueError("gVisor state remained after cleanup")


def _supervise(
    root: Path,
    workspace: Path,
    runsc: Path,
    name: str,
    deadline: float,
    worker: int,
) -> None:
    """Publish one trusted outcome only after verifying teardown."""
    os.set_blocking(worker, False)
    group = root / name
    runtime = [
        str(runsc),
        f"--root={workspace / 'state'}",
        "--rootless=true",
        "--network=none",
        "--ignore-cgroups=true",
    ]
    outcome: dict[str, str | int] = {"code": "unavailable"}
    try:
        _verify_delegation(root)
        group.mkdir()
    except OSError, ValueError:
        pass
    else:
        try:
            outcome = _run(group, runtime, workspace, name, deadline, worker)
        except OSError, ValueError, subprocess.SubprocessError:
            pass
        finally:
            try:
                try:
                    _remove_group(group)
                finally:
                    # No runsc state is created if startup failed before launch.
                    if (workspace / "state").exists():
                        _remove_runtime(runtime, name)
            except OSError, ValueError, subprocess.SubprocessError:
                outcome = {"code": "cleanup_failed"}
    if outcome.get("code") == "cleanup_failed":
        (workspace / "retained-cgroup").write_text(str(group), encoding="utf-8")
    if (
        _worker_status(worker) == b""
        and outcome.get("code") != "cleanup_failed"
    ):
        shutil.rmtree(workspace)
    else:
        (workspace / "outcome").write_text(
            json.dumps(outcome), encoding="ascii"
        )


def main() -> None:
    """Run one fixed trusted child placement or guardian entry point."""
    mode, *arguments = sys.argv[1:]
    if mode == "enter":
        group, *runtime = arguments
        _enter(Path(group), runtime)
        return
    root, workspace, runsc, name, deadline, worker = arguments
    _supervise(
        Path(root),
        Path(workspace),
        Path(runsc),
        name,
        float(deadline),
        int(worker),
    )


if __name__ == "__main__":
    main()
