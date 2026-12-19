"""Verify replay launcher behavior with controlled service commands."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest


def test_replay_does_not_start_target_when_journal_port_is_taken(
    launcher: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject a healthy older Journal while this replay server is starting."""
    requests: list[tuple[str, str | None]] = []

    class ExistingJournal(BaseHTTPRequestHandler):
        """Respond to liveness checks while rejecting the new deployment."""

        def do_GET(self) -> None:
            """Record whether this listener received any new credentials."""
            requests.append((self.path, self.headers.get("Authorization")))
            self.send_response(200 if self.path == "/v1/health" else 401)
            self.end_headers()

    monkeypatch.setenv("TEST_JOURNAL_PORT_OCCUPIED", "1")
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
    monkeypatch.setenv("TEST_TARGET_STATUS", "0")
    monkeypatch.setenv("TEST_TRACE", "")
    provenance = tmp_path / "provenance.json"
    provenance.write_text("{}", encoding="utf-8")
    journal = tmp_path / "journal.json"
    with (
        HTTPServer(("127.0.0.1", 0), ExistingJournal) as existing,
        ThreadPoolExecutor(max_workers=1) as worker,
    ):
        serving = worker.submit(existing.serve_forever)
        monkeypatch.setenv("TEST_JOURNAL_PORT", str(existing.server_port))
        try:
            result = subprocess.run(
                [
                    "bash",
                    str(launcher),
                    str(_prepared_workload(tmp_path)),
                    str(provenance),
                    "30",
                    "",
                    str(journal),
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            connection = HTTPConnection(
                "127.0.0.1", existing.server_port, timeout=2
            )
            try:
                connection.request("GET", "/v1/health")
                assert connection.getresponse().status == 200
            finally:
                connection.close()
        finally:
            existing.shutdown()
            serving.result(timeout=2)
    assert not (tmp_path / "target-started").exists()
    assert not journal.exists()
    assert result.returncode == 1
    assert "did not bind" in result.stderr
    assert requests == [("/v1/health", None)]
    assert (tmp_path / "cleaned-up").exists()


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        ("backend", "Replay Journal source registration does not match."),
        ("execution", "Replay Journal source registration does not match."),
        (
            "unauthorized",
            "Could not verify the replay Journal with its read token.",
        ),
        ("storage", "Replay Journal storage is unavailable."),
    ],
)
def test_replay_requires_both_registered_sources_and_read_access(
    launcher: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    error: str,
) -> None:
    """Stop before ingestion when Journal identity or storage checks fail."""
    monkeypatch.setenv("TEST_JOURNAL_FAILURE", failure)
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
    monkeypatch.setenv("TEST_TARGET_STATUS", "0")
    monkeypatch.setenv("TEST_TRACE", "")
    journal = tmp_path / "journal.json"
    result = subprocess.run(
        [
            "bash",
            str(launcher),
            str(_prepared_workload(tmp_path)),
            "",
            "30",
            "",
            str(journal),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 1
    assert error in result.stderr
    assert "fixture-read-token" not in result.stdout + result.stderr
    assert not (tmp_path / "target-started").exists()
    assert not journal.exists()
    assert (tmp_path / "cleaned-up").exists()


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ("context", "Context configuration differs"),
        ("digest", "hash differs"),
        ("missing", "Expected one llama.cpp preset"),
        ("shape", "Invalid llama.cpp model inventory"),
        ("unavailable", "HTTP 503"),
    ],
)
def test_replay_rejects_incompatible_inventory_before_start(
    launcher: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
    error: str,
) -> None:
    """Reject conflicting or unverified model identities before ingestion."""
    inventory = json.loads(os.environ["TEST_INVENTORY"])
    models = inventory["data"]
    if change == "context":
        arguments = models[0]["status"]["args"]
        arguments[arguments.index("--ctx-size") + 1] = "768"
    elif change == "digest":
        (tmp_path / "answer.gguf").write_bytes(b"changed")
    elif change == "missing":
        models.pop(0)
    elif change == "shape":
        inventory["data"] = {"items": models}
    else:
        monkeypatch.setenv("TEST_MODEL_STATUS", "503")
    monkeypatch.setenv("TEST_INVENTORY", json.dumps(inventory))
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
    result = subprocess.run(
        ["bash", str(launcher), str(_prepared_workload(tmp_path)), "", "30"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 1
    assert error in result.stderr
    assert not (tmp_path / "target-started").exists()
    assert not list((tmp_path / "scratch").iterdir())


@pytest.mark.parametrize("approved", [True, False])
def test_replay_mounts_only_the_approved_sandbox_socket(
    launcher: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    approved: bool,
) -> None:
    """The normal Target entry receives the private capability file alone."""
    workload = _prepared_workload(tmp_path)
    provenance = tmp_path / "provenance.json"
    provenance.write_text("{}", encoding="utf-8")
    private_directory = tmp_path / "private"
    private_directory.mkdir(mode=0o700)
    with (
        socket.socket(socket.AF_UNIX) as listener,
        ThreadPoolExecutor(max_workers=1) as worker,
    ):
        socket_path = private_directory / "s"
        sandbox = str(socket_path)
        listener.bind(sandbox)
        listener.listen(1)
        listener.settimeout(1)
        socket_path.chmod(0o600)

        def reply() -> None:
            peer, _ = listener.accept()
            with peer, peer.makefile("rb") as calls:
                assert calls.readline() == b'{"operation":"ready"}\n'
                response = (
                    b'{"sandbox":"memscope","version":1}\n'
                    if approved
                    else b'{"status":"other service"}\n'
                )
                peer.sendall(response)

        preflight = worker.submit(reply)
        monkeypatch.setenv("TEST_SANDBOX_SOCKET", sandbox)
        monkeypatch.setenv("TEST_TARGET_STATUS", "0")
        monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
        monkeypatch.setenv("TEST_TRACE", "{}")
        result = subprocess.run(
            [
                "bash",
                str(launcher),
                str(workload),
                str(provenance),
                "30",
                "",
                str(tmp_path / "journal"),
                sandbox,
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        preflight.result(timeout=2)
    assert result.returncode == (0 if approved else 2), result.stderr
    assert (tmp_path / "target-finished").exists() is approved


@pytest.mark.parametrize(
    ("target_status", "existing", "expected_status"),
    [(0, False, 0), (124, False, 124), (0, True, 1)],
)
def test_journal_export_exits_without_waiting_for_preview(
    launcher: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    target_status: int,
    existing: bool,
    expected_status: int,
) -> None:
    """Export Journal reads before teardown even when the Target times out."""
    workload = _prepared_workload(tmp_path)
    provenance = tmp_path / "provenance.json"
    provenance.write_text("{}", encoding="utf-8")
    destination = tmp_path / "journal.json"
    if existing:
        destination.write_text("earlier Journal", encoding="utf-8")
    monkeypatch.setenv("TEST_TARGET_STATUS", "0")
    if target_status:
        monkeypatch.setenv("TEST_WAIT_STATUS", str(target_status))
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
    monkeypatch.setenv("TEST_TRACE", "{}" if target_status == 0 else "")

    result = subprocess.run(
        [
            "bash",
            str(launcher),
            str(workload),
            str(provenance),
            "30",
            "",
            str(destination),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == expected_status, result.stderr
    assert destination.read_text(encoding="utf-8") == (
        "earlier Journal" if existing else "saved Journal"
    )
    assert "enter this read token" not in result.stdout
    assert (tmp_path / "cleaned-up").exists()


@pytest.mark.parametrize(
    ("remove_fails", "wrong_response"), [(True, False), (False, True)]
)
def test_transport_failure_preserves_batch_evidence(
    launcher: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    remove_fails: bool,
    wrong_response: bool,
) -> None:
    """Retain private evidence after failed cleanup or request correlation."""
    workload = _prepared_workload(tmp_path)
    provenance = tmp_path / "provenance.json"
    provenance.write_text("{}", encoding="utf-8")
    trace = tmp_path / "trace.json"
    journal = tmp_path / "journal.json"
    if wrong_response:
        monkeypatch.setenv("TEST_WRONG_RESPONSE", "1")
    monkeypatch.setenv("TEST_TARGET_STATUS", "0")
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
    monkeypatch.setenv(
        "TEST_TARGET_REMOVE_STATUS", "42" if remove_fails else "0"
    )
    monkeypatch.setenv("TEST_TRACE", '{"runtime": {}}')
    result = subprocess.run(
        [
            "bash",
            str(launcher),
            str(workload),
            str(provenance),
            "30",
            str(trace),
            str(journal),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == 1, result.stderr
    assert journal.read_text(encoding="utf-8") == "saved Journal"
    assert json.loads(trace.read_text(encoding="utf-8"))["workload"] == {}
    assert (tmp_path / "cleaned-up").exists()
    if remove_fails:
        assert "Target cleanup was not confirmed" in result.stderr
    else:
        assert "Target response does not match the request" in result.stderr


@pytest.mark.parametrize(
    (
        "target_status",
        "delivery_confirmed",
        "existing",
        "cleanup_status",
        "expected_status",
    ),
    [
        (124, None, False, 0, 124),
        (0, True, False, 0, 0),
        (0, True, True, 0, 1),
        (7, False, True, 0, 7),
        (1, False, False, 42, 1),
        (0, True, False, 42, 42),
    ],
)
def test_trace_export_preserves_replay_outcome(
    launcher: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    target_status: int,
    delivery_confirmed: bool | None,
    existing: bool,
    cleanup_status: int,
    expected_status: int,
) -> None:
    """Retain available evidence and preserve the Target's failure and cleanup."""
    workload = _prepared_workload(tmp_path)
    provenance = tmp_path / "provenance.json"
    provenance.write_text('{"dataset": "fixture"}', encoding="utf-8")
    destination = tmp_path / "trace.json"
    if existing:
        destination.write_text("previous trace", encoding="utf-8")

    trace = {
        "journal_delivery_confirmed": delivery_confirmed,
        "runtime": {"sqlite": "fixture-version", "openai": "3.69.1"},
    }
    monkeypatch.setenv("TEST_TARGET_STATUS", str(target_status))
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", str(cleanup_status))
    monkeypatch.setenv(
        "TEST_TRACE",
        json.dumps(trace) if delivery_confirmed is not None else "",
    )

    result = subprocess.run(
        [
            "bash",
            str(launcher),
            str(workload),
            str(provenance),
            "30",
            str(destination),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == expected_status, result.stderr
    assert (tmp_path / "cleaned-up").exists()
    assert not list((tmp_path / "scratch").iterdir())
    if cleanup_status:
        assert (
            f"Compose cleanup failed (exit {cleanup_status})." in result.stderr
        )
    if existing:
        assert destination.read_text(encoding="utf-8") == "previous trace"
    elif delivery_confirmed is None:
        assert not destination.exists()
    else:
        saved_trace = json.loads(destination.read_text(encoding="utf-8"))
        assert saved_trace["journal_delivery_confirmed"] is delivery_confirmed
        assert saved_trace["workload"] == {"dataset": "fixture"}
        runtime = saved_trace["runtime"]
        assert runtime["model_digests"] == {
            role: sha256(role.encode()).hexdigest()
            for role in ("answer", "embedding", "extraction")
        }
        assert runtime["image"] == "fixture-image"
        assert runtime["request_count"] == 2


def _prepared_workload(directory: Path) -> Path:
    """Return one authorized original turn and task from the host side."""
    path = directory / "prepared.json"
    path.write_text(
        json.dumps(
            {
                "history": {
                    "dataset": {
                        "name": "fixture",
                        "revision": "fixture",
                        "variant": "fixture",
                        "digest": "fixture",
                    },
                    "history_id": "example",
                    "sessions": [
                        {
                            "session_id": "earlier",
                            "original_time": None,
                            "messages": [
                                {
                                    "message_id": "original",
                                    "original_role": "user",
                                    "speaker": None,
                                    "content": "Original memory",
                                    "source_locator": "example:1",
                                }
                            ],
                        }
                    ],
                },
                "task": {
                    "task_id": "task",
                    "history_id": "example",
                    "question": "Original question",
                    "original_time": None,
                    "session_count": 1,
                },
            }
        ),
        encoding="utf-8",
    )
    return path


def _wait_for(path: Path, launcher: subprocess.Popen[str]) -> None:
    """Wait for a test service marker or fail if the launcher exits first."""
    deadline = time.monotonic() + 10
    while not path.exists():
        assert launcher.poll() is None, f"Launcher exited before {path.name}"
        assert time.monotonic() < deadline, f"Timed out waiting for {path.name}"
        time.sleep(0.02)


@pytest.mark.parametrize(
    ("signum", "target_running"),
    [(signal.SIGINT, False), (signal.SIGINT, True), (signal.SIGTERM, True)],
)
def test_interrupted_launcher_waits_for_cleanup(
    launcher: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    signum: signal.Signals,
    target_running: bool,
) -> None:
    """Forward shutdown only once and exit after Compose teardown."""
    workload = _prepared_workload(tmp_path)
    provenance = tmp_path / "provenance.json"
    provenance.touch()
    monkeypatch.setenv("TEST_HOLD_CLEANUP", "1")
    monkeypatch.setenv("TEST_HOLD_TARGET", "1" if target_running else "0")
    monkeypatch.setenv("TEST_TARGET_STATUS", "0")
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
    monkeypatch.setenv("TEST_TRACE", "")

    command = [
        sys.executable,
        "-c",
        "import sys; from benchmarks.run import run_launcher; "
        "raise SystemExit(run_launcher(sys.argv[1:]))",
        str(launcher),
        str(workload),
        str(provenance),
        "5",
        "",
        str(tmp_path / "cancelled-journal.json"),
    ]
    with subprocess.Popen(
        command,
        cwd=tmp_path,
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            marker = "target-running" if target_running else "target-finished"
            _wait_for(tmp_path / marker, process)
            os.killpg(process.pid, signum)
            _wait_for(tmp_path / "cleanup-started", process)
            os.killpg(process.pid, signum)
            with pytest.raises(subprocess.TimeoutExpired):
                process.wait(timeout=0.5)
        finally:
            (tmp_path / "release-cleanup").touch()
            _, stderr = process.communicate(timeout=10)

    assert process.returncode == 128 + signum, stderr
    assert "Traceback" not in stderr
    assert (tmp_path / "cleaned-up").exists()
    assert (tmp_path / "cancelled-journal.json").read_text() == "saved Journal"
    assert not list((tmp_path / "scratch").iterdir())
