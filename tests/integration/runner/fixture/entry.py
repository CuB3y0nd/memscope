"""Verify the enforced environment before running the fixed offline control."""

import errno
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

MIB = 1024 * 1024
CGROUP = Path("/sys/fs/cgroup")
DEADLINE_MODEL = "reference:deadline"
DEADLINE_DIGEST = "d" * 64
DEADLINE_OPTIONS = {"num_ctx": 128, "num_predict": 8}
DEADLINE_SOCKET = Path("/run/memscope-model.sock")


def verify_policy(host_canary: Path) -> None:
    """Fail before the task starts if an effective runtime restriction is absent."""
    if (os.getuid(), os.getgid()) != (65532, 65532):
        raise RuntimeError("The Runner fixture requires its non-root identity")
    if {item.name for item in Path("/sys/class/net").iterdir()} != {"lo"}:
        raise RuntimeError("The offline Runner has an external interface")
    if len(Path("/proc/net/route").read_text().splitlines()) != 1:
        raise RuntimeError("The offline Runner has an IP route")
    if host_canary.exists() or Path("/var/run/docker.sock").exists():
        raise RuntimeError("The Runner can see a host file or control socket")
    for variable in (
        "MEMSCOPE_RUNNER_PROBE_CREDENTIAL",
        "OPENAI_API_KEY",
        "MEMSCOPE_READ_TOKEN",
    ):
        if variable in os.environ:
            raise RuntimeError(f"The Runner inherited host variable {variable}")
    if any(
        value
        for name, value in os.environ.items()
        if name.lower().endswith("_proxy")
    ):
        raise RuntimeError("The offline Runner received a proxy setting")

    status = {
        key: value.strip()
        for key, _, value in (
            line.partition(":")
            for line in Path("/proc/self/status").read_text().splitlines()
        )
    }
    if (int(status["CapEff"], 16), status["NoNewPrivs"], status["Seccomp"]) != (
        0,
        "1",
        "2",
    ):
        raise RuntimeError(
            "The Runner has unexpected privilege or seccomp settings"
        )
    try:
        Path("/tmp/runner-preflight-write").touch()
    except OSError as error:
        if error.errno != errno.EROFS:
            raise
    else:
        raise RuntimeError("The Runner root filesystem is writable")

    quota, period = (CGROUP / "cpu.max").read_text().split()
    if quota != period or not quota.isdecimal():
        raise RuntimeError("The Runner CPU quota does not equal one core")
    if int((CGROUP / "memory.max").read_text()) != 128 * MIB:
        raise RuntimeError("The Runner memory limit differs from 128 MiB")
    if int((CGROUP / "memory.swap.max").read_text()) != 0:
        raise RuntimeError("The Runner can use swap")
    if int((CGROUP / "pids.max").read_text()) != 32:
        raise RuntimeError("The Runner PID limit differs from 32")

    work = os.statvfs("/work")
    if work.f_blocks * work.f_frsize != 16 * MIB:
        raise RuntimeError("The Runner workspace limit differs from 16 MiB")


def wait_for_model() -> None:
    """Issue one fixed model call whose HTTP response the fixture holds open."""
    if not DEADLINE_SOCKET.is_socket() or not (
        os.statvfs(DEADLINE_SOCKET).f_flag & os.ST_RDONLY
    ):
        raise RuntimeError("The required model capability is not read-only")
    body = json.dumps(
        {
            "model": DEADLINE_MODEL,
            "messages": [
                {"role": "system", "content": "Answer the inventory question."},
                {"role": "user", "content": "What is the label?"},
            ],
            "tools": [],
            "stream": False,
            "think": False,
            "options": DEADLINE_OPTIONS,
        }
    ).encode()
    headers = (
        "POST /api/chat HTTP/1.1\r\nHost: localhost\r\n"
        f"Content-Length: {len(body)}\r\n\r\n"
    )
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as model:
        model.connect(str(DEADLINE_SOCKET))
        model.sendall(headers.encode("ascii") + body)
        model.recv(1)
    raise RuntimeError("The held model request returned before the deadline")


def main() -> None:
    """Check the environment before running the registered fixture."""
    _, mode, canary = sys.argv
    verify_policy(Path(canary))
    print("Runner restrictions verified.")
    if mode == "gateway-deadline":
        wait_for_model()
    Path("/work/probe").write_text(
        "disposable fixture state\n", encoding="utf-8"
    )
    if mode == "hold":
        with subprocess.Popen(
            [sys.executable, "-I", "-c", "from time import sleep; sleep(60)"]
        ) as child:
            print("Runner fixture process tree started.")
            child.wait()
        raise RuntimeError("The Runner fixture outlasted its deadline")
    if mode != "complete":
        raise ValueError("Unknown Runner fixture mode")
    print("Runner fixture completed.")


if __name__ == "__main__":
    main()
