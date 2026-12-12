"""Exercise actual Sandbox isolation with harmless computation controls."""

import shlex
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import sleep

from memscope_runner.sandbox import Sandbox, SandboxError, SandboxResult

_BOUNDARY_CHECK = """set -eu
test ! -e /var/run/docker.sock
test ! -e /dev/kvm
test ! -w /
python -I - <<'PY'
import os
import resource
import socket
from pathlib import Path

assert (os.getuid(), os.getgid()) == (65534, 65534)
assert [name for _, name in socket.if_nameindex()] == ['lo']
assert len(Path('/proc/net/route').read_text().splitlines()) == 1
status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines())
assert int(status['CapEff'], 16) == 0
assert resource.getrlimit(resource.RLIMIT_NPROC) == (32, 32)
scratch = os.statvfs('/tmp')
assert scratch.f_blocks * scratch.f_frsize == 4 * 1024 * 1024
assert not Path('/tmp/first-call').exists()
Path('/tmp/first-call').touch()
PY
printf '%d\\n' "$((17+25))"
exit 17
"""


def _expect_failure(
    execute: Sandbox, script: str, budget: float, code: str
) -> None:
    """Check the exact bounded failure category through the public executor."""
    try:
        execute.run(script, budget)
    except SandboxError as error:
        if error.code == code:
            return
        raise
    raise RuntimeError(f"Expected Sandbox failure {code}")


def verify_sandbox(runsc: Path, rootfs: Path) -> None:
    """Verify effective guest boundaries and cleanup on the approved runtime."""
    sandbox = Sandbox(runsc, rootfs)
    sandbox.check_available()
    with TemporaryDirectory(prefix="memscope-sandbox-check-") as directory:
        marker = Path(directory) / "host-only"
        marker.touch()
        script = (
            f"test ! -e {shlex.quote(str(marker))} || exit 1\n"
            + _BOUNDARY_CHECK
        )
        for _ in range(2):
            if sandbox.run(script, 10) != SandboxResult(17, "42\n", ""):
                raise RuntimeError("Sandbox did not enforce the fixed boundary")

    _expect_failure(
        sandbox, "python -I -c 'print(8193 * chr(120))'", 10, "output_limit"
    )
    _expect_failure(sandbox, r"printf '\000'", 5, "rejected")
    _expect_failure(sandbox, "sleep 10 & wait", 1.5, "timed_out")

    cancel = Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(sandbox.run, "sleep 10 & wait", 10, cancel=cancel)
        try:
            sleep(0.35)
            _expect_failure(sandbox, "printf busy", 1, "busy")
        finally:
            cancel.set()
        try:
            active.result(timeout=8)
        except SandboxError as error:
            if error.code != "cancelled":
                raise
        else:
            raise RuntimeError("Sandbox did not report cancellation")

    if sandbox.run("printf ready", 5) != SandboxResult(0, "ready", ""):
        raise RuntimeError("The Sandbox did not recover after cleanup")
    print(
        "Sandbox verified isolation, output, deadline, cancellation and cleanup."
    )
