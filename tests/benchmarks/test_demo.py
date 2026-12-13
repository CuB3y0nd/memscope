"""Verify replay launcher behavior with controlled service commands."""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run the repository launcher with disposable stand-ins for its services."""
    launcher = tmp_path / "examples/reference-agent/demo.sh"
    launcher.parent.mkdir(parents=True)
    shutil.copy2(ROOT / launcher.relative_to(tmp_path), launcher)
    for relative in (
        "tools/provision_capture.py",
        "tools/check_sandbox.py",
        "tools/model_preflight.py",
        "replay/profile.py",
        "memory-profile.json",
    ):
        destination = launcher.parent / relative
        destination.parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / destination.relative_to(tmp_path), destination)
    (launcher.parent / "model-profile.json").write_text(
        json.dumps(
            {
                "answer": {"tag": "fixture", "digest": "a" * 64, "options": {}},
                "extraction": {
                    "tag": "fixture",
                    "digest": "a" * 64,
                    "max_tokens": 1024,
                },
                "embedding": {
                    "tag": "vectors",
                    "digest": "b" * 64,
                    "dimensions": 1024,
                },
            }
        ),
        encoding="utf-8",
    )
    adapter = (
        tmp_path / "python/sdk/src/memscope/instrumentation/mem0/adapter.py"
    )
    adapter.parent.mkdir(parents=True)
    adapter.touch()
    adapter.with_name("capture.json").touch()
    (launcher.parent / "tools/export_journal.py").write_text(
        """import os
import sys
from pathlib import Path

config, trace, output = map(Path, sys.argv[1:4])
assert sys.argv[4:] == ['--port', '5700']
assert config.is_file()
assert os.environ['MEMSCOPE_READ_TOKEN']
assert not (Path(os.environ['TEST_DIRECTORY']) / 'cleanup-started').exists()
assert trace.is_file() == bool(os.environ['TEST_TRACE'])
if os.environ.get('TEST_WAIT_STATUS'):
    assert (Path(os.environ['TEST_DIRECTORY']) / 'target-stopped').exists()
with output.open('x') as evidence:
    evidence.write('saved Journal')
""",
        encoding="utf-8",
    )
    commands = tmp_path / "bin"
    commands.mkdir()
    real_timeout = shutil.which("timeout")
    assert real_timeout is not None

    def executable(path: Path, body: str) -> None:
        path.write_text(
            "#!/usr/bin/env bash\nset -eu\n" + body, encoding="utf-8"
        )
        path.chmod(0o755)

    executable(
        commands / "cargo",
        '[[ "$*" == "build --locked -p memscope-cli --bin memscope" ]]\n',
    )
    executable(commands / "pnpm", "exit 0\n")
    executable(
        commands / "tar",
        """case " $* " in
    *" python/sdk/src/memscope/instrumentation/mem0/adapter.py "*) ;;
    *) exit 3 ;;
esac
case " $* " in
    *" python/sdk/src/memscope/instrumentation/mem0/capture.json "*) exit 4 ;;
esac
""",
    )
    executable(commands / "uv", 'exec "$TEST_PYTHON" "${@:5}"\n')
    monkeypatch.setenv(
        "TEST_INVENTORY",
        json.dumps(
            {
                "models": [
                    {
                        "name": "fixture",
                        "digest": "a" * 64,
                        "details": {
                            "quantization_level": "Q4_K_M",
                            "embedding_length": 4096,
                        },
                    },
                    {
                        "name": "vectors",
                        "digest": "b" * 64,
                        "details": {
                            "quantization_level": "Q8_0",
                            "embedding_length": 1024,
                        },
                    },
                    {"name": "unrelated", "digest": "private"},
                ]
            }
        ),
    )
    executable(
        commands / "curl",
        """case "${@: -1}" in
    */api/version)
        printf '%s\n' '{"version":"0.40.19"}'
        exit "${TEST_VERSION_STATUS:-0}" ;;
    */api/tags)
        printf '%s\n' "$TEST_INVENTORY"
        exit "${TEST_TAGS_STATUS:-0}" ;;
esac
""",
    )
    executable(
        commands / "docker",
        """case " $* " in
    *" config "*) printf '%s\n' '{"x-demo":{"port":5700,"ollama_url":"http://127.0.0.1:11434"}}' ;;
    *" port postgres "*) printf '%s\n' '127.0.0.1:55432' ;;
    *" port qdrant "*) printf '%s\n' '127.0.0.1:56333' ;;
    *" build --iidfile "*)
        case " $* " in
            *" --force-rm "*) printf '%s\n' 'fixture-image' > "$3" ;;
            *) exit 3 ;;
        esac
        ;;
    *" run --interactive --init "*) touch "$TEST_DIRECTORY/target-started"; exec simulate-target "$@" ;;
    *" stop --timeout 3 "*) touch "$TEST_DIRECTORY/target-stopped" ;;
    *" rm --force "*) exit "${TEST_TARGET_REMOVE_STATUS:-0}" ;;
    *" down --volumes "*)
        touch "$TEST_DIRECTORY/cleanup-started"
        if [[ ${TEST_HOLD_CLEANUP:-} == 1 ]]; then
            until [[ -f "$TEST_DIRECTORY/release-cleanup" ]]; do sleep 0.02; done
        fi
        touch "$TEST_DIRECTORY/cleaned-up"
        exit "$TEST_COMPOSE_DOWN_STATUS"
        ;;
esac
""",
    )
    executable(
        commands / "simulate-target",
        """sdk_mounted=
output_mounted=
sandbox_mounted=
for argument in "$@"; do
    case "$argument" in
        type=bind,source=*,target=/opt/target/memscope-sdk.toml,readonly)
            sdk_path=${argument#type=bind,source=}
            sdk_path=${sdk_path%,target=/opt/target/memscope-sdk.toml,readonly}
            [[ -f "$sdk_path" && -n "$MEMSCOPE_BACKEND_TOKEN" && -n "$MEMSCOPE_EXECUTION_TOKEN" ]]
            if grep -q -e "$MEMSCOPE_BACKEND_TOKEN" -e "$MEMSCOPE_EXECUTION_TOKEN" "$sdk_path"; then
                exit 9
            fi
            sdk_mounted=1
            ;;
        type=bind,source=*,target=/output)
            trace_dir=${argument#type=bind,source=}
            trace_dir=${trace_dir%,target=/output}
            if [[ -n "$TEST_TRACE" ]]; then
                printf '%s\n' "$TEST_TRACE" > "$trace_dir/trace.json"
            fi
            output_mounted=1
            ;;
        type=bind,source=*,target=/opt/target/sandbox.sock,readonly)
            sandbox_path=${argument#type=bind,source=}
            sandbox_path=${sandbox_path%,target=/opt/target/sandbox.sock,readonly}
            [[ "$sandbox_path" == "$TEST_SANDBOX_SOCKET" && -S $sandbox_path ]]
            sandbox_mounted=1
            ;;
        type=bind,*) exit 10 ;;
    esac
done
[[ -n "$sdk_mounted" && -n "$output_mounted" ]]
if [[ -n ${TEST_SANDBOX_SOCKET:-} ]]; then
    [[ -n "$sandbox_mounted" && " $* " == *" --sandbox-socket /opt/target/sandbox.sock "* ]]
else
    [[ -z "$sandbox_mounted" && " $* " != *" --sandbox-socket "* ]]
fi
"$TEST_PYTHON" -c '
import json
import os
import sys
from pathlib import Path

frames = [json.loads(line) for line in sys.stdin]
assert [item["operation"] for item in frames] == ["ingest", "task"]
assert len({item["request_id"] for item in frames}) == 2
assert all("label" not in item and "dataset" not in item for item in frames)
assert frames[0]["messages"] == [{"role": "user", "content": "Original memory"}]
result = [
    {"request_id": item["request_id"], "status": "completed", "result": {}}
    for item in frames
]
if os.environ.get("TEST_WRONG_RESPONSE"):
    result[-1]["request_id"] = "mismatched"
for item in result:
    print(json.dumps(item))
Path(os.environ["TEST_DIRECTORY"], "target-finished").touch()
'
exit "$TEST_TARGET_STATUS"
""",
    )
    executable(
        commands / "timeout",
        """[[ "$1" == --foreground && "$2" == --kill-after=5s ]]
[[ "$4" == docker && "$5" == run ]]
if [[ ${TEST_HOLD_TARGET:-} == 1 ]]; then
    exec "$TEST_REAL_TIMEOUT" "$1" "$2" "$3" bash -c '
        touch "$TEST_DIRECTORY/target-running"
        exec sleep "$1"
    ' _ "$3"
fi
if [[ -n "${TEST_WAIT_STATUS:-}" ]]; then
    exit "$TEST_WAIT_STATUS"
fi
exec "${@:4}"
""",
    )
    server = tmp_path / "target/debug/memscope"
    server.parent.mkdir(parents=True)
    executable(
        server,
        '[[ -r memscope-capture.json && "$*" == "serve --listen 127.0.0.1:5700 --web-dir "* ]]\n'
        'while [[ ! -f "$TEST_DIRECTORY/release-cleanup" && '
        '( ! -f "$TEST_DIRECTORY/target-finished" || ${TEST_HOLD_CLEANUP:-} == 1 ) ]]; '
        "do sleep 0.02; done\n",
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("TMPDIR", str(scratch))
    monkeypatch.setenv("PATH", str(commands), prepend=":")
    monkeypatch.setenv("TEST_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("TEST_PYTHON", sys.executable)
    monkeypatch.setenv("TEST_REAL_TIMEOUT", real_timeout)
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    monkeypatch.delenv("CARGO_TARGET_DIR", raising=False)
    return launcher


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ("dimension", "Embedding dimensions differ"),
        ("digest", "digest differs"),
        ("missing", "Local model missing"),
        ("duplicate", "Duplicate model"),
        ("shape", "Invalid Ollama model inventory"),
        ("unavailable", "Ollama model inventory unavailable"),
    ],
)
def test_replay_rejects_incompatible_inventory_before_start(
    demo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
    error: str,
) -> None:
    """Reject conflicting or unverified model identities before ingestion."""
    inventory = json.loads(os.environ["TEST_INVENTORY"])
    models = inventory["models"]
    if change == "dimension":
        models[1]["details"]["embedding_length"] = 768
    elif change == "digest":
        models[1]["digest"] = "unqualified"
    elif change == "missing":
        models.pop(1)
    elif change == "shape":
        models.insert(0, None)
    elif change == "unavailable":
        monkeypatch.setenv("TEST_TAGS_STATUS", "28")
    else:
        models.insert(0, {"name": "vectors", "digest": "unqualified"})
    monkeypatch.setenv("TEST_INVENTORY", json.dumps(inventory))
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
    result = subprocess.run(
        ["bash", str(demo), str(_prepared_workload(tmp_path)), "", "30"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 1
    assert error in result.stderr
    assert "Traceback" not in result.stderr
    assert not (tmp_path / "target-started").exists()
    assert not list((tmp_path / "scratch").iterdir())


def test_replay_keeps_unavailable_model_metadata_unknown(
    demo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep verified identities when the server supplies only partial details."""
    inventory = json.loads(os.environ["TEST_INVENTORY"])
    del inventory["models"][1]["details"]
    inventory["models"][0]["details"]["quantization_level"] = "unknown"
    monkeypatch.setenv("TEST_INVENTORY", json.dumps(inventory))
    monkeypatch.setenv("TEST_VERSION_STATUS", "28")
    monkeypatch.setenv("TEST_COMPOSE_DOWN_STATUS", "0")
    monkeypatch.setenv("TEST_TARGET_STATUS", "0")
    monkeypatch.setenv("TEST_TRACE", '{"runtime": {}}')
    provenance = tmp_path / "provenance.json"
    provenance.write_text("{}", encoding="utf-8")
    trace = tmp_path / "trace.json"
    result = subprocess.run(
        [
            "bash",
            str(demo),
            str(_prepared_workload(tmp_path)),
            str(provenance),
            "30",
            str(trace),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    runtime = json.loads(trace.read_text(encoding="utf-8"))["runtime"]
    assert runtime["model_digests"]["vectors"] == "b" * 64
    assert runtime["ollama_preflight"] == {
        "server_version": None,
        "quantization": {"fixture": None, "vectors": None},
        "embedding_dimensions": None,
    }


@pytest.mark.parametrize("approved", [True, False])
def test_replay_mounts_only_the_approved_sandbox_socket(
    demo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, approved: bool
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
                str(demo),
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
    [(0, False, 0), (124, False, 124), (0, True, 1), (124, True, 124)],
)
def test_journal_export_exits_without_waiting_for_preview(
    demo: Path,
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
            str(demo),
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
    demo: Path,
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
            str(demo),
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
        (1, False, False, 0, 1),
        (124, None, False, 0, 124),
        (0, True, False, 0, 0),
        (0, True, True, 0, 1),
        (7, False, True, 0, 7),
        (1, False, False, 42, 1),
        (0, True, False, 42, 42),
    ],
)
def test_trace_export_preserves_replay_outcome(
    demo: Path,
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
        "runtime": {"sqlite": "fixture-version", "ollama": "0.6.5"},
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
            str(demo),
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
        assert json.loads(destination.read_text(encoding="utf-8")) == {
            "journal_delivery_confirmed": delivery_confirmed,
            "workload": {"dataset": "fixture"},
            "runtime": {
                "sqlite": "fixture-version",
                "ollama": "0.6.5",
                "model_digests": {
                    "fixture": "a" * 64,
                    "vectors": "b" * 64,
                },
                "ollama_preflight": {
                    "server_version": "0.40.19",
                    "quantization": {"fixture": "Q4_K_M", "vectors": "Q8_0"},
                    "embedding_dimensions": 1024,
                },
                "image": "fixture-image",
                "task_transport": "jsonl",
                "request_count": 2,
            },
        }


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
    demo: Path,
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
        "import sys; from benchmarks.run import _run_launcher; "
        "raise SystemExit(_run_launcher(sys.argv[1:]))",
        str(demo),
        str(workload),
        str(provenance),
        "5",
    ]
    with subprocess.Popen(
        command,
        cwd=ROOT,
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as launcher:
        try:
            marker = "target-running" if target_running else "target-finished"
            _wait_for(tmp_path / marker, launcher)
            os.killpg(launcher.pid, signum)
            _wait_for(tmp_path / "cleanup-started", launcher)
            os.killpg(launcher.pid, signum)
            with pytest.raises(subprocess.TimeoutExpired):
                launcher.wait(timeout=0.5)
        finally:
            (tmp_path / "release-cleanup").touch()
            _, stderr = launcher.communicate(timeout=10)

    assert launcher.returncode == 128 + signum, stderr
    assert "Traceback" not in stderr
    assert (tmp_path / "cleaned-up").exists()
    assert not list((tmp_path / "scratch").iterdir())
