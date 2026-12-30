"""Exercise an isolated restored Target through its ordinary process entry."""

import json
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryFile
from time import monotonic
from uuid import uuid4

from benchmark_agent.memory.context import RecallPolicy
from benchmark_agent.protocol import read_request_id
from memscope_runner.docker import (
    CONTAINER_ID,
    DOCKER_TIMEOUT,
    IMAGE_ID,
    OWNER_LABEL,
    docker,
    remove_attempt,
)

from benchmarks.runner.gateway import MODEL_SOCKET, ModelCapability
from benchmarks.runner.restored.capture_socket import (
    CAPTURE_ORIGIN,
    CAPTURE_SOCKET,
)
from benchmarks.runner.restored.checkpoint import MAX_CHECKPOINT_BYTES
from benchmarks.runner.restored.container import (
    container_arguments,
    prepare_history,
)
from benchmarks.runner.restored.provider_entry import RECORDED_RECALL
from benchmarks.runner.restored.responses import (
    CAPTURE_DRAIN_SECONDS,
    LIVE_TASK_SECONDS,
    correlate,
    decode_object,
    read_frame,
    split_capture_completion,
)

# Includes confinement and native readiness, separate from the application budget.
_ATTEMPT_TIMEOUT = 55
_BOOTSTRAP_SECONDS = 45


@dataclass(frozen=True)
class RestoredCapabilities:
    """Attempt-scoped read-only sockets and generated SDK settings."""

    model: ModelCapability
    capture: Path
    live_embeddings: bool = False
    expected_records: int | None = None
    before_tasks: Callable[[bytes], None] | None = None
    retain_capture_completion: Callable[[dict[str, object]], None] | None = None
    replay_post_count: int | None = None
    recorded_tools: Path | None = None
    recorded_native_day: str | None = None
    recorded_recall: Path | None = None


@dataclass(frozen=True)
class RestoredResult:
    """An ordered application reply with its Worker-assigned request identity."""

    request_id: str
    result: dict[str, object]


@dataclass(frozen=True)
class RestoredWorkload:
    """The ordinary application replies and separate finite SDK claims."""

    results: tuple[RestoredResult, ...]
    capture_completion: dict[str, object]
    post: dict[str, object] | None = None


def run_restored(
    image: str,
    vector_container: str,
    history: Path,
    collection: str,
    native_scope: str,
    frames: tuple[dict[str, object], ...],
    canary: Path,
    *,
    capabilities: RestoredCapabilities | None = None,
) -> RestoredWorkload:
    """Dispatch a finite ordered test workload once on an independent copy.

    Only the restored Qdrant's isolated network namespace, the attempt's
    SQLite directory, and the read-only qualification harness are accessible
    to the application. Use the same application arguments as a normal
    start against an existing native store. Any ambiguous terminal response
    fails the entire control. Teardown uses the exact attempt ownership tag.
    """
    if not (
        IMAGE_ID.fullmatch(image)
        and CONTAINER_ID.fullmatch(vector_container)
        and history.is_absolute()
        and "," not in str(history)
        and len(frames) in (1, 2)
    ):
        raise ValueError("Expected a verified image, native copy and workload")
    extra_mounts: list[str] = []
    replay = (
        capabilities is not None and capabilities.replay_post_count is not None
    )
    if capabilities is not None:
        # The application receives only the attempt's SDK token.
        mounts = [
            (capabilities.model.address, MODEL_SOCKET),
            (capabilities.capture, CAPTURE_SOCKET),
        ]
        if capabilities.recorded_tools is not None:
            if not replay:
                raise ValueError(
                    "Tool recordings require exact dependency replay"
                )
            mounts.append(
                (
                    capabilities.recorded_tools,
                    "/run/memscope-recorded-tools.json",
                )
            )
        if capabilities.recorded_recall is not None:
            if not replay:
                raise ValueError(
                    "Recorded recall requires exact dependency replay"
                )
            mounts.append((capabilities.recorded_recall, RECORDED_RECALL))
        for mount, destination in mounts:
            if not mount.is_absolute() or "," in str(mount):
                raise ValueError("Expected an exact restricted mount path")
            extra_mounts.extend(
                ("--mount", f"type=bind,src={mount},dst={destination},readonly")
            )
        extra_mounts.extend(
            (
                "--env",
                f"MEMSCOPE_URL={CAPTURE_ORIGIN}",
                "--env",
                "MEMSCOPE_SDK_TOKEN",
            )
        )
    prepare_history(history)
    owner = f"{OWNER_LABEL}={uuid4().hex}"
    request_ids = tuple(map(read_request_id, frames))
    if len(set(request_ids)) != len(frames) or any(
        frame.get("history_id") != native_scope for frame in frames
    ):
        raise ValueError("Each approved task needs a distinct reserved request")
    requests = b"".join(
        (json.dumps(frame, ensure_ascii=False, allow_nan=False) + "\n").encode()
        for frame in frames
    )
    workload_timeout = (
        _BOOTSTRAP_SECONDS
        + len(frames) * LIVE_TASK_SECONDS
        + CAPTURE_DRAIN_SECONDS
    )
    try:
        created = docker(
            [
                *container_arguments(owner, vector_container, history),
                *extra_mounts,
                "--entrypoint",
                "/opt/target/.venv/bin/python",
                image,
                "-m",
                "benchmarks.runner.restored.provider_entry",
                collection,
                str(canary),
                str(len(frames)),
                str(capabilities.expected_records or 0)
                if capabilities
                else "0",
                (
                    "replay"
                    if replay
                    else "control"
                    if capabilities is None
                    else "live-embedding"
                    if capabilities.live_embeddings
                    else "live"
                ),
                native_scope
                if capabilities and capabilities.before_tasks is not None
                else "",
                str(capabilities.replay_post_count)
                if replay and capabilities
                else "0",
                capabilities.recorded_native_day or ""
                if replay and capabilities
                else "",
            ],
            timeout=DOCKER_TIMEOUT,
        )
        container = created.stdout.decode().strip()
        if not CONTAINER_ID.fullmatch(container):
            raise RuntimeError("Docker did not return a Runner container ID")
        command = ["docker", "start", "--attach", "--interactive", container]
        try:
            if (
                capabilities is not None
                and capabilities.before_tasks is not None
            ):
                reply = _with_checkpoint(
                    command,
                    requests,
                    capabilities.before_tasks,
                    workload_timeout,
                )
            else:
                reply = subprocess.run(
                    command,
                    input=requests,
                    capture_output=True,
                    timeout=workload_timeout
                    if capabilities
                    else _ATTEMPT_TIMEOUT,
                    check=True,
                ).stdout
        except (TimeoutError, subprocess.TimeoutExpired) as error:
            raise WorkloadTimedOut(
                "The isolated application reached its deadline"
            ) from error
        completion: dict[str, object] = {}
        post = None
        if capabilities is not None:
            reply, completion = split_capture_completion(
                reply, len(request_ids) + int(replay)
            )
            if replay:
                *business, post_line, _ = reply.split(b"\n")
                post = decode_object(post_line)
                reply = b"\n".join(business) + b"\n"
            if capabilities.retain_capture_completion is not None:
                capabilities.retain_capture_completion(completion)
        results = tuple(
            RestoredResult(request_id, reply)
            for request_id, reply in zip(
                request_ids, correlate(reply, request_ids), strict=True
            )
        )
        return RestoredWorkload(results, completion, post)
    finally:
        if capabilities is not None:
            capabilities.model.interrupt()
        remove_attempt(owner)


class WorkloadTimedOut(TimeoutError):
    """A started local workload reached its deadline before cleanup."""


def task_frame(
    request: str, scope: str, question: str, index: int = 0
) -> dict[str, object]:
    """Use the same complete JSON Lines entry for admission and dispatch."""
    return {
        "request_id": request,
        "operation": "task",
        "task_id": f"restored-{index}",
        "history_id": scope,
        "session_id": f"restored-workload-{index}",
        "question": question,
        "recall": asdict(RecallPolicy()),
    }


def probe_frames(scope: str, *questions: str) -> tuple[dict[str, object], ...]:
    """Create ordinary task inputs for newly proposed independent probes."""
    return tuple(
        task_frame(uuid4().hex, scope, question, index)
        for index, question in enumerate(questions)
    )


def _with_checkpoint(
    command: list[str],
    requests: bytes,
    verify: Callable[[bytes], None],
    timeout: int,
) -> bytes:
    """Accept the supervisor frame outside the guest before giving it task input."""
    deadline = monotonic() + timeout
    with (
        TemporaryFile() as diagnostic,
        subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=diagnostic,
        ) as process,
    ):
        try:
            if process.stdout is None:
                raise RuntimeError(
                    "The restored Target has no response channel"
                )
            verify(
                read_frame(
                    process.stdout, timeout=25, limit=MAX_CHECKPOINT_BYTES + 1
                )[:-1]
            )
            stdout, _ = process.communicate(
                requests, timeout=max(0.1, deadline - monotonic())
            )
            if process.returncode != 0:
                diagnostic.seek(0)
                raise subprocess.CalledProcessError(
                    process.returncode,
                    command,
                    output=stdout,
                    stderr=diagnostic.read(8192),
                )
            return stdout
        finally:
            if process.poll() is None:
                process.kill()
