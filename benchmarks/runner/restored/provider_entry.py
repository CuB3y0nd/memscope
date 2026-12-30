"""Run the ordinary application against a controlled loopback model provider."""

import json
import os
import subprocess
import sys
import time
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import ClassVar
from urllib.request import Request, urlopen

from benchmark_agent.model.prompt import MEMORY_PREFIX
from benchmark_agent.profile import EMBEDDING_TIMEOUT_SECONDS, PROFILE
from benchmark_agent.protocol import MAX_FRAME_BYTES
from httpx import Client, HTTPTransport, TransportError

from benchmarks.runner.restored.capture_socket import (
    CAPTURE_SOCKET,
    guest_capture,
)
from benchmarks.runner.restored.checkpoint import (
    capture_checkpoint,
    run_after_checkpoint,
)
from benchmarks.runner.restored.responses import (
    CAPTURE_DRAIN_SECONDS,
    LIVE_TASK_SECONDS,
    MAX_COMPLETION_BYTES,
    decode_object,
)

_MODEL_SOCKET = "/run/memscope-model.sock"
_RECORDED_TOOLS = "/run/memscope-recorded-tools.json"
RECORDED_RECALL = "/run/memscope-recorded-recall.json"
_PROVIDER_PORT = 18080
_NATIVE_PORT = 6333
_RESPONSE_MARKER = "Observed restored memory: "
_READINESS = 15
_CONTROL_TIMEOUT = 35
_MAX_MODEL_FRAME = 64 * 1024
_CAPTURE_COMPLETION = Path("/work/capture-completion.json")


class Provider(BaseHTTPRequestHandler):
    """Accept only bounded embeddings and tool-free text requests."""

    embeddings: ClassVar[int] = 0
    answers: ClassVar[int] = 0
    allow_controlled_answers: ClassVar[bool] = True
    live_embeddings: ClassVar[bool] = False
    replay: ClassVar[bool] = False

    timeout = 5

    def _reply(self, status: int, payload: dict[str, object]) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        """Return a fixed vector or expose the actual received memory text."""
        length = self.headers.get("Content-Length", "")
        if (
            not length.isascii()
            or not length.isdecimal()
            or len(length) > 5
            or not 0 < int(length) <= _MAX_MODEL_FRAME
        ):
            self._reply(400, {"error": "Invalid provider request length"})
            return
        raw = self.rfile.read(int(length))
        if Provider.replay:
            self._relay(raw)
            return
        body = json.loads(raw)
        model = body.get("model")
        if (
            self.path == "/v1/embeddings"
            and model == PROFILE["embedding"]["name"]
            and type(body.get("input")) is list
            and len(body["input"]) == 1
        ):
            Provider.embeddings += 1
            if Provider.live_embeddings:
                self._relay(raw)
                return
            dimensions = PROFILE["embedding"]["dimensions"]
            self._reply(
                200,
                {
                    "object": "list",
                    "model": model,
                    "data": [
                        {
                            "object": "embedding",
                            "index": 0,
                            "embedding": [1.0] + [0.0] * (dimensions - 1),
                        }
                    ],
                },
            )
        elif (
            self.allow_controlled_answers
            and self.path == "/v1/chat/completions"
            and model == PROFILE["answer"]["name"]
            and not body.get("tools")
            and body.get("stream", False) is False
        ):
            memories = [
                message["content"].removeprefix(MEMORY_PREFIX)
                for message in body["messages"]
                if message["role"] == "user"
                and message["content"].startswith(MEMORY_PREFIX)
            ]
            if len(memories) != 1:
                self._reply(422, {"error": "Expected one restored memory"})
                return
            task = body["messages"][-1]
            if task["role"] != "user":
                self._reply(422, {"error": "Expected a task question"})
                return
            Provider.answers += 1
            self._reply(
                200,
                {
                    "model": model,
                    "id": "chatcmpl-control",
                    "created": 0,
                    "object": "chat.completion",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": task["content"]
                                + "\n"
                                + _RESPONSE_MARKER
                                + memories[0],
                            },
                        }
                    ],
                },
            )
        else:
            self._reply(403, {"error": "Unregistered provider request"})

    def _relay(self, body: bytes) -> None:
        """Use only the fixed host capability for the unchanged wire request."""
        try:
            with Client(
                transport=HTTPTransport(uds=_MODEL_SOCKET),
                base_url="http://model",
                timeout=EMBEDDING_TIMEOUT_SECONDS,
                trust_env=False,
            ) as client:
                response = client.post(self.path, content=body)
            self._reply(response.status_code, response.json())
        except TransportError, ValueError:
            self._reply(502, {"error": "The model capability failed"})


def _verify_before_start(canary: Path) -> None:
    """Check effective limits before allowing the application to start."""
    statuses = dict(
        line.split(":", 1)
        for line in Path("/proc/self/status").read_text().splitlines()
        if ":" in line
    )
    if (
        os.getuid() == 0
        or not os.statvfs("/").f_flag & os.ST_RDONLY
        or {port.name for port in Path("/sys/class/net").iterdir()} != {"lo"}
        or canary.exists()
        or Path("/var/run/docker.sock").exists()
        or int(statuses["CapEff"], 16)
        or statuses["NoNewPrivs"].strip() != "1"
        or statuses["Seccomp"].strip() != "2"
    ):
        raise RuntimeError("Benchmark Agent isolation did not qualify")
    deadline = time.monotonic() + _READINESS
    while time.monotonic() < deadline:
        try:
            with urlopen(
                f"http://127.0.0.1:{_NATIVE_PORT}/readyz", timeout=0.5
            ) as reply:
                if reply.status == 200:
                    return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("Restored Qdrant readiness was not observed")


def main(
    collection: str,
    canary: Path,
    expected_tasks: int,
    expected_records: int,
    *,
    live: bool,
    live_embeddings: bool,
    checkpoint_scope: str,
    replay: bool = False,
    post_count: int = 0,
    recorded_native_day: str = "",
) -> int:
    """Launch a fixed application build after confinement and readiness checks."""
    _verify_before_start(canary)
    if expected_records:
        count = Request(
            f"http://127.0.0.1:{_NATIVE_PORT}/collections/{collection}/points/count",
            data=b'{"exact":true}',
            headers={"Content-Type": "application/json"},
        )
        with urlopen(count, timeout=3) as response:
            if json.load(response)["result"]["count"] != expected_records:
                raise RuntimeError(
                    "Restored inventory does not match the checkpoint"
                )
    os.environ["MEMSCOPE_MODEL_URL"] = f"http://127.0.0.1:{_PROVIDER_PORT}/v1"
    Provider.allow_controlled_answers = not live
    Provider.live_embeddings = live_embeddings
    Provider.replay = replay
    capability = guest_capture() if live else nullcontext()
    if live and any(
        not Path(path).is_socket() or not os.statvfs(path).f_flag & os.ST_RDONLY
        for path in (CAPTURE_SOCKET, _MODEL_SOCKET)
    ):
        raise RuntimeError(
            "Required read-only execution capabilities are unavailable"
        )
    if replay and (
        not Path(RECORDED_RECALL).is_file()
        or not os.statvfs(RECORDED_RECALL).f_flag & os.ST_RDONLY
    ):
        raise RuntimeError("The recorded recall capability is unavailable")
    with (
        capability,
        HTTPServer(("127.0.0.1", _PROVIDER_PORT), Provider) as provider,
    ):
        thread = Thread(target=provider.serve_forever)
        thread.start()
        try:
            command = [
                sys.executable,
                "/opt/target/run.py",
                "--history-db",
                "/native/history.sqlite",
                "--collection",
                collection,
                "--session-db",
                "/native/sessions.sqlite",
                *(
                    ("--model-socket", _MODEL_SOCKET)
                    if live and not replay
                    else ()
                ),
                *(
                    ("--recorded-bash", _RECORDED_TOOLS)
                    if replay and Path(_RECORDED_TOOLS).is_file()
                    else ()
                ),
                *(
                    ("--recorded-native-day", recorded_native_day)
                    if replay and recorded_native_day
                    else ()
                ),
                *(("--recorded-recall", RECORDED_RECALL) if replay else ()),
                *(
                    ("--capture-completion-output", str(_CAPTURE_COMPLETION))
                    if live
                    else ()
                ),
            ]
            timeout = (
                expected_tasks * LIVE_TASK_SECONDS + CAPTURE_DRAIN_SECONDS
                if live
                else _CONTROL_TIMEOUT
            )
            if checkpoint_scope:
                if expected_tasks not in (1, 2):
                    raise ValueError(
                        "The checkpoint runner expects a bounded workload"
                    )

                def read_workload() -> bytes:
                    frames = [
                        sys.stdin.buffer.readline(MAX_FRAME_BYTES + 1)
                        for _ in range(expected_tasks)
                    ]
                    if any(
                        not frame.endswith(b"\n")
                        or len(frame) > MAX_FRAME_BYTES
                        for frame in frames
                    ) or sys.stdin.buffer.read(1):
                        raise ValueError(
                            "The task frames differ from the bounded workload"
                        )
                    return b"".join(frames)

                def publish_checkpoint() -> None:
                    checkpoint = capture_checkpoint(
                        collection, checkpoint_scope, expected_records
                    )
                    sys.stdout.buffer.write(
                        json.dumps(checkpoint, ensure_ascii=False).encode()
                        + b"\n"
                    )
                    sys.stdout.buffer.flush()

                result = run_after_checkpoint(
                    command,
                    read_workload,
                    publish_checkpoint,
                    timeout,
                    forward=sys.stdout.buffer.write,
                )
            else:
                result = subprocess.run(
                    command,
                    timeout=timeout,
                    check=False,
                ).returncode
        finally:
            provider.shutdown()
            thread.join()
    if result == 0 and (Provider.embeddings, Provider.answers) != (
        0 if replay else expected_tasks,
        0 if live else expected_tasks,
    ):
        raise RuntimeError("Unexpected actual embedding or answer call count")
    if result == 0 and replay:
        post = capture_checkpoint(collection, checkpoint_scope, post_count)
        sys.stdout.buffer.write(
            json.dumps({"post": post}, ensure_ascii=False).encode() + b"\n"
        )
    if live:
        _forward_completion()
    return result


def _forward_completion() -> None:
    """Forward only the SDK ending after the application and gateway stopped."""
    issue = None
    completion: dict[str, object] = {}
    try:
        with _CAPTURE_COMPLETION.open("rb") as reports:
            data = reports.read(MAX_COMPLETION_BYTES + 1)
        if len(data) > MAX_COMPLETION_BYTES:
            raise ValueError(
                "The SDK completion report exceeded its frame limit"
            )
        completion = decode_object(data)
    except FileNotFoundError:
        issue = "missing_frame"
    except OSError, ValueError:
        issue = "invalid_frame"
    ending = (
        json.dumps(
            {"capture_completion": {"reports": completion, "issue": issue}}
        ).encode()
        + b"\n"
    )
    if len(ending) > MAX_COMPLETION_BYTES:
        ending = (
            b'{"capture_completion":{"reports":{},"issue":"invalid_frame"}}\n'
        )
    sys.stdout.buffer.write(ending)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    raise SystemExit(
        main(
            sys.argv[1],
            Path(sys.argv[2]),
            int(sys.argv[3]),
            int(sys.argv[4]),
            live=sys.argv[5] in ("live", "live-embedding", "replay"),
            live_embeddings=sys.argv[5] == "live-embedding",
            checkpoint_scope=sys.argv[6],
            replay=sys.argv[5] == "replay",
            post_count=int(sys.argv[7]),
            recorded_native_day=sys.argv[8],
        )
    )
