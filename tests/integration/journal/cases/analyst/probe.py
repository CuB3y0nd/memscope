"""Verify an optional App Server on a disposable Journal without a model Turn."""

import json
import os
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from transport.http import (
    EXECUTION_SOURCE,
    FIXTURE,
    READ_TOKEN,
    WireObject,
    request,
    submit,
)

from cases.analyst.assessment import observed_relationships, verified_assessment
from cases.analyst.bridge import (
    MAX_FRAME,
    TRACE_TOOL,
    JournalSocket,
    TraceGrant,
)
from cases.queries.mcp import rpc
from cases.queries.memory_sources import record_use

ENTRY_TIMEOUT = 20
APP_SERVER_TIMEOUT = 180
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
def bridge_at(
    endpoint: Path, grant: TraceGrant, *, idle_timeout: float = 10
) -> Iterator[None]:
    """Serve the private test socket until the App Server exits."""
    with JournalSocket(str(endpoint), grant, idle_timeout) as bridge:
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


def verify_app_server(
    run: Sequence[str],
    endpoint: Path,
    driver: Path,
    grant: TraceGrant,
    denied_event: str,
) -> None:
    """Compare the Rust client's App Server read with the authorized HTTP read.

    The anonymous socketpair carries the App Server's stdio. The launcher owns
    Compose and the relay grant, and the Rust driver inherits only its socket.
    """
    expected = request(
        f"events/{grant.source_id}/{grant.event_id}/sources", token=READ_TOKEN
    )
    rpc("tools/list", token=None, status=401)
    app_stdio, client_stdio = socket.socketpair()
    with (
        app_stdio,
        client_stdio,
        subprocess.Popen(
            [
                *run,
                "--volume",
                f"{endpoint}:/run/memscope/journal.sock:ro",
                "analyst",
            ],
            stdin=app_stdio.fileno(),
            stdout=app_stdio.fileno(),
        ) as process,
    ):
        app_stdio.close()
        try:
            result = subprocess.run(
                [driver, grant.source_id, grant.event_id, denied_event],
                stdin=client_stdio.fileno(),
                stdout=subprocess.PIPE,
                env={},
                check=True,
                timeout=APP_SERVER_TIMEOUT,
            )
        finally:
            client_stdio.close()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                # The shell's cleanup trap also removes the named container.
                process.kill()
                process.wait()
        assert process.returncode == 0, process.returncode
        assert json.loads(result.stdout) == expected


def verify_bridge(endpoint: Path, grant: TraceGrant) -> None:
    """Check the socket itself denies extra arguments and oversized frames."""
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        client.connect(str(endpoint))
        with client.makefile("rb") as incoming:
            for ident, params in enumerate(
                (
                    {"name": "inspect_memory", "arguments": {}},
                    {
                        "name": TRACE_TOOL,
                        "arguments": {**grant.arguments(), "scope": "other"},
                    },
                    {
                        "name": TRACE_TOOL,
                        "arguments": {
                            **grant.arguments(),
                            "source_id": "other",
                        },
                    },
                    {"name": TRACE_TOOL, "arguments": {}},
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


def verify_assessments(trace: WireObject) -> None:
    """Keep exact evidence and reject unsupported model proposals."""
    observed = observed_relationships(trace)
    assert len(observed) == 4
    labels = [link["kind"] for link in observed]
    assert (
        verified_assessment(
            trace, {"links": list(reversed(labels)), "task_cause": "unknown"}
        )
        == observed
    )
    relation = observed[-1]
    assert verified_assessment(
        trace, {"links": ["included_fragment"], "task_cause": "unknown"}
    ) == [relation]

    missing = {
        **trace,
        "recall": None,
        "version": None,
        "write": None,
        "extraction": None,
    }
    assert (
        verified_assessment(missing, {"links": [], "task_cause": "unknown"})
        == []
    )
    for links in (
        ["made_up_relationship"],
        ["included_fragment", "included_fragment"],
        [{**relation, "from": relation["to"], "to": relation["from"]}],
        [{**relation, "position": 1}],
    ):
        assert (
            verified_assessment(
                trace, {"links": links, "task_cause": "unknown"}
            )
            is None
        )
    assert (
        verified_assessment(trace, {"links": labels, "task_cause": "proven"})
        is None
    )
    assert (
        verified_assessment(
            {**trace, "extraction": None},
            {"links": labels, "task_cause": "unknown"},
        )
        is None
    )


def controlled_trace() -> tuple[TraceGrant, str]:
    """Record two independently addressable tasks, each with a complete trace."""
    operation, write = json.loads(
        FIXTURE.with_name("extraction-observations.json").read_text()
    )["events"]
    submit([operation, write])
    hit = {
        "native_id": write["payload"]["native_id"],
        "text": write["payload"]["text"],
        "mutation_event_id": write["event_id"],
    }
    allowed, _ = record_use(hit)
    denied, _ = record_use(hit)
    grant = TraceGrant(EXECUTION_SOURCE, allowed["event_id"])
    for event in (grant.event_id, denied["event_id"]):
        trace = request(
            f"events/{grant.source_id}/{event}/sources", token=READ_TOKEN
        )
        assert trace["stop"] is None and trace["extraction"] is not None
        verify_assessments(trace)
    return grant, denied["event_id"]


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
        grant, denied_event = controlled_trace()
        with bridge_at(endpoint, grant):
            verify_bridge(endpoint, grant)
            verify_app_server(
                run, endpoint, Path(sys.argv[3]), grant, denied_event
            )
    finally:
        canary.unlink()
    print(
        "App Server traced one authorized context and denied the same tool for a different context."
    )


if __name__ == "__main__":
    main()
