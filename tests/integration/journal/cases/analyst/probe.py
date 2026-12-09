"""Verify an optional App Server on a disposable Journal without a model Turn."""

import json
import os
import socket
import socketserver
import subprocess
import sys
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from transport.http import READ_TOKEN, request

from cases.analyst.app_server import AppServerRpc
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
    elif nested.returncode == 1 and any(
        line.startswith("bwrap:")
        and ("namespace" in line or "loopback" in line)
        and any(
            reason in line
            for reason in (
                "no permissions",
                "operation not permitted",
                "permission denied",
            )
        )
        for line in nested.stderr.lower().splitlines()
    ):
        print("Nested bwrap namespace setup was denied in this environment.")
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
    ) as process:
        assert process.stdin is not None and process.stdout is not None
        client = AppServerRpc(process.stdin, process.stdout, ENTRY_TIMEOUT)
        try:
            info = client.apply(
                "initialize",
                {"clientInfo": {"name": "memscope-check", "version": "1"}},
                ident=1,
            )
            assert "0.174.0" in info["userAgent"]
            client.apply("initialized", {})
            account = client.apply("account/read", {}, ident=2)
            assert account["account"] is None
            thread = client.apply(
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
            available = client.apply(
                "mcpServerStatus/list",
                {
                    "threadId": thread["id"],
                    "serverName": "memscope",
                    "detail": "toolsAndAuthOnly",
                },
                ident=4,
            )
            assert available["nextCursor"] is None
            (server,) = available["data"]
            assert server["name"] == "memscope"
            assert set(server["tools"]) == {"list_sources"}
            result = client.apply(
                "mcpServer/tool/call",
                dict(args, tool="list_sources"),
                ident=5,
            )
            assert (
                result["structuredContent"] == expected
                and not result["isError"]
            )
            denied = client.apply(
                "mcpServer/tool/call",
                dict(
                    args,
                    tool="inspect_memory",
                    arguments={
                        "version_id": "00000000-0000-4000-8000-000000000000"
                    },
                ),
                ident=6,
                error=True,
            )
            assert denied["code"] == -32601, denied
        finally:
            process.stdin.close()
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
        client.finish()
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
