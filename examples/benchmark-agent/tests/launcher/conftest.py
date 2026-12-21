"""Run the real replay launcher with disposable local service stand-ins."""

import json
import os
import shutil
import socket
import sys
from collections.abc import Iterator
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def launcher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Run the repository launcher with disposable stand-ins for its services."""
    launcher = tmp_path / "examples/benchmark-agent/replay.sh"
    launcher.parent.mkdir(parents=True)
    shutil.copy2(ROOT / launcher.relative_to(tmp_path), launcher)
    for relative in (
        "tools/check_journal.py",
        "tools/provision_capture.py",
        "tools/check_sandbox.py",
        "tools/journal_evidence.py",
        "benchmark_agent/model/inventory.py",
        "benchmark_agent/profile.py",
        "memory-profile.json",
    ):
        destination = launcher.parent / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / destination.relative_to(tmp_path), destination)
    profiles = {}
    inventory = []
    for role in ("answer", "extraction", "embedding"):
        artifact = tmp_path / f"{role}.gguf"
        artifact.write_bytes(role.encode())
        profiles[role] = {
            "name": role,
            "file": artifact.name,
            "sha256": sha256(role.encode()).hexdigest(),
            "context_tokens": 4096,
            **(
                {"dimensions": 1024}
                if role == "embedding"
                else {"max_tokens": 1024}
                if role == "extraction"
                else {
                    "options": {"temperature": 0, "max_tokens": 16, "seed": 42}
                }
            ),
        }
        extra = (
            [
                "--embeddings",
                "--pooling",
                "last",
                "--batch-size",
                "4096",
                "--ubatch-size",
                "4096",
            ]
            if role == "embedding"
            else ["--reasoning", "off"]
        )
        inventory.append(
            {
                "id": role,
                "owned_by": "llamacpp",
                "status": {
                    "args": [
                        "--model",
                        str(artifact),
                        "--ctx-size",
                        "4096",
                        "--parallel",
                        "1",
                        "--no-context-shift",
                        "--no-cache-prompt",
                        "--cache-ram",
                        "0",
                        *extra,
                    ]
                },
            }
        )
    (launcher.parent / "model-profile.json").write_text(
        json.dumps(profiles), encoding="utf-8"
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
assert sys.argv[4:] == ['--port', os.environ['TEST_JOURNAL_PORT']]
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
    real_curl = shutil.which("curl")
    assert real_timeout is not None and real_curl is not None

    def executable(path: Path, body: str) -> None:
        path.write_text(
            "#!/usr/bin/env bash\nset -eu\n" + body, encoding="utf-8"
        )
        path.chmod(0o755)

    executable(
        commands / "cargo",
        '[[ "$*" == "build --locked -p memscope-server --bins" ]]\n',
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
    monkeypatch.setenv("TEST_INVENTORY", json.dumps({"data": inventory}))
    executable(
        commands / "curl",
        """case "${@: -1}" in
    */v1/health)
        if [[ ${TEST_JOURNAL_PORT_OCCUPIED:-} == 1 ]]; then
            exec "$TEST_REAL_CURL" "$@"
        fi ;;
esac
""",
    )
    executable(
        commands / "docker",
        """case " $* " in
    *" config "*) printf '{"x-replay":{"port":%s,"model_url":"http://127.0.0.1:%s/v1"}}\n' "$TEST_JOURNAL_PORT" "$TEST_MODEL_PORT" ;;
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
        """sdk_token_forwarded=
sdk_origin_forwarded=
output_mounted=
sandbox_mounted=
for argument in "$@"; do
    case "$argument" in
        MEMSCOPE_SDK_TOKEN)
            [[ -n "$MEMSCOPE_SDK_TOKEN" ]]
            sdk_token_forwarded=1
            ;;
        MEMSCOPE_URL)
            [[ "$MEMSCOPE_URL" == "http://127.0.0.1:$TEST_JOURNAL_PORT" ]]
            sdk_origin_forwarded=1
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
[[ -n "$sdk_token_forwarded" && -n "$sdk_origin_forwarded" && -n "$output_mounted" ]]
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
    server = tmp_path / "target/debug/memscope-server"
    server.parent.mkdir(parents=True)
    server.with_name("memscope-worker").touch()
    executable(
        server,
        '[[ -r memscope-capture.json && "$*" == "--listen 127.0.0.1:$TEST_JOURNAL_PORT --web-dir "* ]]\n'
        'exec "$TEST_PYTHON" "$TEST_DIRECTORY/journal.py"\n',
    )
    (tmp_path / "journal.py").write_text(
        """import json
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

registration = json.loads(Path("memscope-capture.json").read_text())
failure = os.environ.get("TEST_JOURNAL_FAILURE")


class ReplayJournal(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/v1/health":
            if failure == "storage":
                self.send_error(503)
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
            return
        if self.path != "/v1/settings":
            self.send_error(404)
            return
        if (self.headers.get("Authorization") != "Bearer " + os.environ["MEMSCOPE_READ_TOKEN"]
                or failure == "unauthorized"):
            self.send_error(401)
            return
        self.send_response(200)
        self.end_headers()
        sources = {
            f"{side}_source_id": (
                "another-source" if failure == side else registration[side]["id"]
            )
            for side in ("backend", "execution")
        }
        self.wfile.write(json.dumps({"capture_sources": sources}).encode())


if os.environ.get("TEST_JOURNAL_PORT_OCCUPIED"):
    time.sleep(1)
directory = Path(os.environ["TEST_DIRECTORY"])
with HTTPServer(("127.0.0.1", int(os.environ["TEST_JOURNAL_PORT"])), ReplayJournal) as server:
    print(f"MemScope listening on http://127.0.0.1:{server.server_port}", flush=True)
    server.timeout = 0.02
    while not (directory / "release-cleanup").exists() and (
        not (directory / "target-finished").exists()
        or os.environ.get("TEST_HOLD_CLEANUP") == "1"
    ):
        server.handle_request()
""",
        encoding="utf-8",
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("TMPDIR", str(scratch))
    monkeypatch.setenv("PATH", str(commands), prepend=":")
    monkeypatch.setenv("TEST_DIRECTORY", str(tmp_path))
    with socket.socket() as port:
        port.bind(("127.0.0.1", 0))
        monkeypatch.setenv("TEST_JOURNAL_PORT", str(port.getsockname()[1]))
    monkeypatch.setenv("MEMSCOPE_READ_TOKEN", "fixture-read-token")
    monkeypatch.setenv("TEST_PYTHON", sys.executable)
    monkeypatch.setenv("TEST_REAL_TIMEOUT", real_timeout)
    monkeypatch.setenv("TEST_REAL_CURL", real_curl)
    monkeypatch.setenv(
        "PYTHONPATH",
        os.pathsep.join([str(ROOT), str(ROOT / "python/runner/src")]),
    )
    monkeypatch.delenv("CARGO_TARGET_DIR", raising=False)

    class ModelInventory(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            assert self.path == "/v1/models"
            result = os.environ["TEST_INVENTORY"].encode()
            self.send_response(int(os.environ.get("TEST_MODEL_STATUS", "200")))
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

    with HTTPServer(("127.0.0.1", 0), ModelInventory) as model_server:
        monkeypatch.setenv("TEST_MODEL_PORT", str(model_server.server_port))
        worker = Thread(target=model_server.serve_forever)
        worker.start()
        try:
            yield launcher
        finally:
            model_server.shutdown()
            worker.join()
