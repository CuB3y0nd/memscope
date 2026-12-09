"""Verify an optional App Server on a disposable Journal without a model Turn."""

import json
import os
import queue
import socket
import socketserver
import subprocess
import sys
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from transport.http import READ_TOKEN, WireObject, request

from cases.analyst.bridge import MAX_FRAME, JournalBridge
from cases.queries.mcp import rpc

ENTRY_TIMEOUT = 20
ISOLATION_SCRIPT = """
test "$(id -u)" = 65532
test "$(ls /sys/class/net)" = lo
test -z "$(ip route)"
test ! -e "$1"
test ! -e /var/run/docker.sock
test -z "${MEMSCOPE_READ_TOKEN+x}"
test -z "${OPENAI_API_KEY+x}"
test -z "$ALL_PROXY$HTTP_PROXY$HTTPS_PROXY$all_proxy$http_proxy$https_proxy"
grep -qE '^CapEff:[[:space:]]+0+$' /proc/self/status
grep -qE '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
grep -qE '^Seccomp:[[:space:]]+2$' /proc/self/status
awk '$2 == "/" && $4 ~ /(^|,)ro(,|$)/ { found=1 } END { exit !found }' /proc/mounts
touch /work/probe
if /usr/bin/nc -zw 1 192.0.2.1 443; then exit 1; fi
"""


def verify_container(run: Sequence[str], canary: Path) -> None:
    """Check effective container restrictions and report nested sandbox status."""
    shell = [*run, "--entrypoint", "/bin/sh", "analyst", "-ec"]
    subprocess.run(
        [*shell, ISOLATION_SCRIPT, "analyst-isolation", str(canary)],
        check=True,
        timeout=ENTRY_TIMEOUT,
    )
    print(
        "Analyst container passed filesystem, identity, and network checks.",
        flush=True,
    )
    nested = subprocess.run(
        [
            *shell,
            "exec /opt/codex/codex-resources/bwrap --unshare-all "
            "--ro-bind / / -- /bin/true",
        ],
        check=False,
        timeout=ENTRY_TIMEOUT,
        capture_output=True,
        text=True,
    )
    if nested.returncode == 0:
        print(
            "Nested bwrap started a harmless command under this Docker policy."
        )
    elif "permissions to create a new namespace" in nested.stderr:
        print(
            "Docker denied a nested bwrap namespace under the effective policy."
        )
    else:
        raise RuntimeError(
            f"Unexpected nested bwrap result: {nested.stderr.strip()}"
        )


@contextmanager
def bridge_at(endpoint: Path) -> Iterator[None]:
    """Serve the private test socket until the App Server exits."""
    with socketserver.UnixStreamServer(str(endpoint), JournalBridge) as bridge:
        # The scratch directory is private on the host. Mount only this socket
        # into the container, whose worker UID need not match the host account.
        endpoint.chmod(0o666)
        worker = threading.Thread(target=bridge.serve_forever, daemon=True)
        worker.start()
        try:
            yield
        finally:
            bridge.shutdown()
            worker.join()
            endpoint.unlink()


def receive(stream: IO[str], inbox: queue.Queue[WireObject | None]) -> None:
    """Read bounded App Server replies and signal when its stream closes."""
    try:
        while line := stream.readline(MAX_FRAME + 1):
            if len(line) > MAX_FRAME or not line.endswith("\n"):
                raise RuntimeError(
                    "App Server exceeded the test frame boundary"
                )
            message = json.loads(line)
            if isinstance(message, dict):
                inbox.put(message)
    finally:
        inbox.put(None)


def apply(
    stream: IO[str],
    inbox: queue.Queue[WireObject | None],
    method: str,
    params: WireObject,
    *,
    ident: int | None = None,
    error: bool = False,
) -> WireObject:
    """Send one App Server message and verify its matching result or refusal."""
    message: WireObject = {"jsonrpc": "2.0", "method": method, "params": params}
    if ident is not None:
        message["id"] = ident
    stream.write(json.dumps(message) + "\n")
    stream.flush()
    if ident is None:
        return {}
    while (received := inbox.get(timeout=ENTRY_TIMEOUT)) is not None:
        if received.get("id") == ident:
            key = "error" if error else "result"
            value = received.get(key)
            assert isinstance(value, dict), (method, received)
            return value
    raise RuntimeError(f"App Server closed its stream during {method}")


def verify_app_server(run: Sequence[str], name: str, endpoint: Path) -> None:
    """Read registered sources through a clean temporary App Server Thread."""
    expected = request("sources", token=READ_TOKEN)
    rpc("tools/list", token=None, status=401)
    with subprocess.Popen(
        [
            *run,
            "--volume",
            f"{endpoint}:/run/memscope/journal.sock:ro",
            "analyst",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ) as process:
        assert process.stdin is not None and process.stdout is not None
        inbox: queue.Queue[WireObject | None] = queue.Queue()
        reader = threading.Thread(
            target=receive, args=(process.stdout, inbox), daemon=True
        )
        reader.start()
        stream = process.stdin
        try:
            info = apply(
                stream,
                inbox,
                "initialize",
                {"clientInfo": {"name": "memscope-check", "version": "1"}},
                ident=1,
            )
            assert "0.174.0" in info["userAgent"]
            apply(stream, inbox, "initialized", {})
            account = apply(stream, inbox, "account/read", {}, ident=2)
            assert account["account"] is None
            thread = apply(
                stream,
                inbox,
                "thread/start",
                {
                    "ephemeral": True,
                    "sandbox": "read-only",
                    "approvalPolicy": "never",
                    "cwd": "/work",
                },
                ident=3,
            )["thread"]
            assert thread["ephemeral"] is True
            args = {
                "threadId": thread["id"],
                "server": "memscope",
                "arguments": {},
            }
            result = apply(
                stream,
                inbox,
                "mcpServer/tool/call",
                dict(args, tool="list_sources"),
                ident=4,
            )
            assert (
                result["structuredContent"] == expected
                and not result["isError"]
            )
            apply(
                stream,
                inbox,
                "mcpServer/tool/call",
                dict(args, tool="inspect_memory"),
                ident=5,
                error=True,
            )
        finally:
            stream.close()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                subprocess.run(
                    ["docker", "rm", "-f", name],
                    check=False,
                    timeout=5,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                process.wait(timeout=5)
            reader.join(timeout=1)
        assert process.returncode == 0, process.returncode


def verify_bridge(endpoint: Path) -> None:
    """Check the socket itself denies extra arguments and oversized frames."""
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        client.connect(str(endpoint))
        with client.makefile("rb") as incoming:
            for ident, params in enumerate(
                (
                    {"name": "inspect_memory", "arguments": {}},
                    {"name": "list_sources", "arguments": {"scope": "other"}},
                ),
                start=1,
            ):
                payload = {
                    "jsonrpc": "2.0",
                    "id": ident,
                    "method": "tools/call",
                    "params": params,
                }
                client.sendall(json.dumps(payload).encode() + b"\n")
                response = json.loads(incoming.readline())
                assert response["error"]["code"] == -32601
                assert response["id"] == ident
            client.sendall(b" " * MAX_FRAME + b"{}\n")
            assert incoming.readline() == b""


def main() -> None:
    """Build the pinned image and exercise the real, authorized Journal read."""
    compose = [
        "docker",
        "compose",
        "--env-file",
        os.devnull,
        "--file",
        sys.argv[1],
        "--project-name",
        sys.argv[2],
    ]
    subprocess.run([*compose, "build", "analyst"], check=True, timeout=600)
    name = sys.argv[2]
    run = [*compose, "run", "--no-deps", "--rm", "-T", "--name", name]
    canary = Path.cwd() / "analyst-host-canary"
    canary.touch(exist_ok=False)
    try:
        verify_container(run, canary)
        endpoint = Path.cwd() / "analyst-journal.sock"
        with bridge_at(endpoint):
            verify_bridge(endpoint)
            verify_app_server(run, name, endpoint)
    finally:
        canary.unlink()
    print(
        "App Server accepted one authorized Journal read and denied an undeclared tool."
    )


if __name__ == "__main__":
    main()
