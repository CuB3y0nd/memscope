"""Verify an optional App Server on a disposable Journal without a model Turn."""

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from fixtures.selected_checks import (
    TerminationChecks,
    persist_termination_checks,
    record_terminal_events,
)
from fixtures.task_capture import (
    RUN_REPORT_LIMIT,
    capture_report,
    record_task_starts,
    run_report,
)
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)
from transport.mcp import finding_request, inspect_request, rpc

from cases.analyst.bridge import MAX_FRAME, EvidenceBridge

ENTRY_TIMEOUT = 20
# Docker preparation, App Server work, graceful exit, and verified removal
# have separate inner deadlines. Leave room for all of them before recovery.
APP_SERVER_TIMEOUT = 285
DOCKER_TIMEOUT = 15
ISOLATION_SCRIPT = """
test "$(id -u)" = 65532
test "$(ls /sys/class/net)" = lo
test -z "$(ip route)"
test ! -e "$1"
test ! -e /var/run/docker.sock
test -z "${MEMSCOPE_READ_TOKEN+x}"
test -z "${OPENAI_API_KEY+x}"
test -z "${DATABASE_URL+x}"
test -z "$ALL_PROXY$HTTP_PROXY$HTTPS_PROXY$all_proxy$http_proxy$https_proxy"
grep -qE '^CapEff:[[:space:]]+0+$' /proc/self/status
grep -qE '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
grep -qE '^Seccomp:[[:space:]]+2$' /proc/self/status
awk '$2 == "/" && $4 ~ /(^|,)ro(,|$)/ { found=1 } END { exit !found }' /proc/mounts
touch /work/probe
if /usr/bin/nc -zw 1 192.0.2.1 443; then exit 1; fi
# Exercise the two HTTPS origins needed by managed ChatGPT auth and model access.
for authority in auth.openai.com chatgpt.com; do
    if /usr/bin/nc -zw 1 "$authority" 443 >/dev/null 2>&1; then exit 1; fi
done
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
        "Analyst container passed filesystem, identity, and network checks "
        "including direct ChatGPT authentication and model route denials.",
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
def bridge_at(endpoint: Path, allowed: Sequence[WireObject]) -> Iterator[None]:
    """Serve the private test socket until the App Server exits."""
    with EvidenceBridge(str(endpoint), allowed) as bridge:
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


def _containers_named(name: str) -> list[str]:
    """List only the container owned by this preflight attempt."""
    result = subprocess.run(
        [
            "docker",
            "container",
            "ls",
            "--all",
            "--quiet",
            "--filter",
            f"name=^/{name}$",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=DOCKER_TIMEOUT,
    )
    return result.stdout.splitlines()


def inspect_check(check_id: str) -> WireObject:
    """Inspect an exact stored result without expanding its checked subject."""
    return inspect_request({"kind": "check", "check_id": check_id})


def verify_held_check(held_id: str, missing_id: str) -> None:
    """Compare the direct public transports for the held and missing controls."""
    for check_id in (held_id, missing_id):
        assert request(f"checks/{check_id}", 404, token=READ_TOKEN) == {
            "error": "not_found"
        }
    held = rpc("tools/call", inspect_check(held_id))["result"]
    missing = rpc("tools/call", inspect_check(missing_id))["result"]
    assert held == missing
    assert held["isError"] is True
    assert held["structuredContent"] == {"error": "not_found"}


def read_finding_controls(
    checks: TerminationChecks,
) -> tuple[WireObject, WireObject]:
    """Read the two public Findings and exclude the held violation."""
    inbox = request("findings", token=READ_TOKEN)["findings"]
    by_check = {entry["check_id"]: entry for entry in inbox}
    assert set(by_check) == {
        checks.approved["check_id"],
        checks.sibling["check_id"],
    }
    approved = by_check[checks.approved["check_id"]]
    sibling = by_check[checks.sibling["check_id"]]
    assert approved.pop("summary") is None and sibling.pop("summary") is None
    assert approved["subject"] == checks.approved["subject"]
    assert approved["through"] == checks.approved["through"]
    return approved, sibling


def verify_app_server(
    endpoint: Path,
    driver: Path,
    image: str,
    runs: tuple[str, str],
    through: str,
    approved_reports: tuple[list[WireObject], list[WireObject]],
    checks: TerminationChecks,
    missing_id: str,
    findings: tuple[WireObject, WireObject],
) -> None:
    """Compare the App Server reads with HTTP at the exact admitted position."""
    allowed, denied = runs
    path = f"runs/{EXECUTION_SOURCE}/{allowed}"
    actual = request(f"{path}?through={through}", token=READ_TOKEN)
    assert actual["coverage"]["through"] == through
    assert not actual["tools"] and not actual["tools_truncated"]
    newest = request(path, token=READ_TOKEN)
    assert int(newest["coverage"]["through"]) > int(through)
    assert newest["coverage"]["sources"][0]["status"] == "partial"
    request(f"runs/{EXECUTION_SOURCE}/{denied}", token=READ_TOKEN)
    check, sibling = checks.approved, checks.sibling
    terminal = actual["result"]
    assert (
        terminal is not None
        and terminal["event_id"] == check["subject"]["event_id"]
    )
    for persisted in (check, sibling):
        assert (
            request(f"checks/{persisted['check_id']}", token=READ_TOKEN)
            == persisted
        )
    approved_finding, sibling_finding = findings
    finding_refs = [
        finding_request(item["id"], item["revision"])["arguments"]
        for item in findings
    ]
    expected_finding = request(
        f"findings/{approved_finding['id']}/{approved_finding['revision']}",
        token=READ_TOKEN,
    )
    assert expected_finding == {
        "finding": approved_finding,
        "current": True,
        "explanation": None,
        "repair_attempts": [],
    }
    assert request(
        f"findings/{sibling_finding['id']}/{sibling_finding['revision']}",
        token=READ_TOKEN,
    ) == {
        "finding": sibling_finding,
        "current": True,
        "explanation": None,
        "repair_attempts": [],
    }
    expected = {
        "kind": "run",
        "run_id": allowed,
        "start": {
            "source_id": EXECUTION_SOURCE,
            "event_id": actual["start"]["event_id"],
        },
        "contexts": [],
        "contexts_truncated": False,
        "tools": [],
        "tools_truncated": False,
        "result": {
            "reference": check["subject"],
            "outcome": terminal["outcome"],
            "contents": [],
        },
        "recalls": [],
        "recalls_truncated": False,
        "coverage": actual["coverage"],
    }
    rpc("tools/list", token=None, status=401)
    attempt = uuid.uuid4()
    name = f"memscope-analyst-{attempt.hex}"
    try:
        process = subprocess.run(
            [
                driver,
                str(endpoint),
                image,
                str(attempt),
                allowed,
                through,
                denied,
                check["check_id"],
                sibling["check_id"],
                checks.held["check_id"],
                missing_id,
                json.dumps(finding_refs),
            ],
            stdout=subprocess.PIPE,
            env={},
            check=True,
            timeout=APP_SERVER_TIMEOUT,
        )
        evidence = json.loads(process.stdout)
        assert evidence["check"] == {"kind": "check", "result": check}
        assert evidence["finding"] == expected_finding
        intake = evidence["intake"]
        assert intake == {
            "goal": "Use the granted run and check to report a falsifiable hypothesis and any evidence gaps.",
            "finding": finding_refs[0],
            "check_id": check["check_id"],
            "check": check["check"],
            "subject": check["subject"],
            "through": through,
            "current": True,
            "granted_run": {
                "kind": "run",
                "run_id": allowed,
                "through": through,
            },
        }
        full_reads = {key: evidence[key] for key in ("finding", "check")}
        assert len(json.dumps(intake).encode()) < len(
            json.dumps(full_reads).encode()
        )
        read = evidence["run"]
        assert read == expected
        for source, source_id, status, reports in zip(
            read["coverage"]["sources"],
            (SOURCE_ID, EXECUTION_SOURCE),
            ("unknown", "partial"),
            approved_reports,
            strict=True,
        ):
            assert source["source_id"] == source_id
            assert source["status"] == status and source["truncated"] is False
            assert [entry["report"] for entry in source["gaps"]] == [
                run_report(report) for report in reversed(reports)
            ]
    finally:
        remaining = _containers_named(name)
        if remaining:
            subprocess.run(
                ["docker", "rm", "--force", *remaining],
                check=True,
                capture_output=True,
                timeout=DOCKER_TIMEOUT,
            )
            if _containers_named(name):
                raise RuntimeError(
                    "Analyst preflight container remains after recovery"
                )
            raise RuntimeError(
                "Analyst preflight launcher recovered a leftover container"
            )


def verify_bridge(
    endpoint: Path, run: WireObject, check: WireObject, finding: WireObject
) -> None:
    """Deny expanded grants, altered historical positions, and oversized frames."""
    reference = run["arguments"]["reference"]
    different_position = str(int(reference["through"]) - 1)
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        client.connect(str(endpoint))
        with client.makefile("rb") as incoming:
            for ident, params in enumerate(
                (
                    {
                        "name": "search_memories",
                        "arguments": {"query": "office"},
                    },
                    {
                        "name": "inspect_evidence",
                        "arguments": {**run["arguments"], "scope": "other"},
                    },
                    inspect_request(
                        {**reference, "through": different_position}
                    ),
                    inspect_request(
                        check["arguments"]["reference"],
                        {"kind": "memory_text", "maximum_bytes": 1},
                    ),
                    finding_request(
                        finding["arguments"]["id"],
                        str(int(finding["arguments"]["revision"]) + 1),
                    ),
                    {"name": "list_findings", "arguments": {}},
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


def _handle_termination(signum: int, _frame: object) -> None:
    """Unwind through the probe's scoped cleanup on a launcher stop."""
    raise SystemExit(128 + signum)


def main() -> None:
    """Build the pinned image and exercise the real, authorized Journal read."""
    signal.signal(signal.SIGTERM, _handle_termination)
    compose = [
        "docker",
        "compose",
        "--env-file",
        os.devnull,
        "--file",
        sys.argv[1],
        "--project-name",
        f"memscope-analyst-check-{os.getpid()}",
    ]
    subprocess.run([*compose, "build", "analyst"], check=True, timeout=600)
    image = subprocess.run(
        [
            "docker",
            "image",
            "inspect",
            "--format",
            "{{.Id}}",
            "memscope-local/analyst:codex-0.179.0",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=DOCKER_TIMEOUT,
    ).stdout.strip()
    run = [*compose, "run", "--no-deps", "--rm", "--pull", "never", "-T"]
    canary = Path.cwd() / "analyst-host-canary"
    canary.touch(exist_ok=False)
    try:
        verify_container(run, canary)
        endpoint = Path.cwd() / "analyst-journal.sock"
        approved, denied, producer, epoch = (
            str(uuid.uuid4()) for _ in range(4)
        )
        # The accepted maximum-width label expands sixfold during JSON encoding.
        session_id = "\x01" * 128
        record_task_starts(session_id=session_id, run_ids=(approved, denied))
        event_ids = record_terminal_events((approved, denied), session_id)
        backend_reports = [
            capture_report(
                producer,
                epoch,
                sequence,
                "acknowledgement_unconfirmed",
                session_id=session_id,
                run_id=approved,
            )
            for sequence in range(RUN_REPORT_LIMIT)
        ]
        execution_reports = [
            capture_report(
                producer,
                epoch,
                sequence,
                "queue_full",
                session_id=session_id,
                run_id=approved,
            )
            for sequence in range(RUN_REPORT_LIMIT)
        ]
        sibling = capture_report(
            producer,
            epoch,
            RUN_REPORT_LIMIT,
            "queue_full",
            session_id=session_id,
            run_id=denied,
        )
        request("events", token=INGEST_TOKEN, gaps=[*backend_reports, sibling])
        request("events", token=EXECUTION_TOKEN, gaps=execution_reports)
        through: str = request(
            f"runs/{EXECUTION_SOURCE}/{approved}", token=READ_TOKEN
        )["coverage"]["through"]
        checks = persist_termination_checks(event_ids, through)
        findings = read_finding_controls(checks)
        late_loss = capture_report(
            producer,
            epoch,
            RUN_REPORT_LIMIT + 1,
            "queue_full",
            session_id=session_id,
            run_id=approved,
        )
        request("events", token=INGEST_TOKEN, gaps=[late_loss])
        allowed = inspect_request(
            {"kind": "run", "run_id": approved, "through": through}
        )
        check_call = inspect_check(checks.approved["check_id"])
        finding_call = finding_request(
            findings[0]["id"], findings[0]["revision"]
        )
        direct = rpc("tools/call", check_call)["result"]
        assert direct["isError"] is False
        assert direct["structuredContent"] == {
            "kind": "check",
            "result": checks.approved,
        }
        rpc("tools/call", check_call, token=None, status=401)
        invalid_section = rpc(
            "tools/call",
            inspect_request(
                check_call["arguments"]["reference"],
                {"kind": "memory_text", "maximum_bytes": 1},
            ),
        )["result"]
        assert invalid_section["isError"] is True
        held_id = checks.held["check_id"]
        missing_id = str(uuid.uuid4())
        verify_held_check(held_id, missing_id)
        # Include both negative controls in the exact relay grant so that
        # the Journal's visibility check, not the relay, must deny them.
        with bridge_at(
            endpoint,
            [
                allowed,
                check_call,
                finding_call,
                inspect_check(held_id),
                inspect_check(missing_id),
            ],
        ):
            verify_bridge(endpoint, allowed, check_call, finding_call)
            verify_app_server(
                endpoint,
                Path(sys.argv[2]),
                image,
                (approved, denied),
                through,
                (backend_reports, execution_reports),
                checks,
                missing_id,
                findings,
            )
    finally:
        canary.unlink()
    print(
        "The offline App Server exposed no account and rejected the quota read. "
        "App Server read the approved task, check, and Finding revision. "
        "The investigation intake used only the goal, exact references, and current applicability. "
        "Unpinned reads, implicit subject access, and the existing sibling task, check, and Finding were denied. "
        "A held violation returned the same result as a missing check in HTTP, MCP and the App Server, including inside an exact relay grant."
    )


if __name__ == "__main__":
    main()
