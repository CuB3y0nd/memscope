"""Exercise an isolated restored Target through its ordinary process entry."""

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryFile
from time import monotonic
from uuid import uuid4

from runner.gateway import MODEL_SOCKET, ModelCapability
from runner.restored.capture_socket import CAPTURE_ORIGIN, CAPTURE_SOCKET
from runner.restored.checkpoint import read_checkpoint
from runner.restored.responses import correlate, split_capture_completion
from runner.worker import (
    CONTAINER_ID,
    DOCKER_TIMEOUT,
    IMAGE_ID,
    OWNER_LABEL,
    PROXY_VARIABLES,
    _docker,
    _remove,
)

# Includes confinement and native readiness, separate from the application budget.
_ATTEMPT_TIMEOUT = 55
_LIVE_ATTEMPT_TIMEOUT = 75
_QUALIFICATION = Path(__file__).parent.resolve()
_GUEST_FILES = (
    "provider_entry.py",
    "capture_socket.py",
    "checkpoint.py",
    "responses.py",
)


@dataclass(frozen=True)
class RestoredCapabilities:
    """Attempt-scoped read-only sockets and generated SDK settings."""

    model: ModelCapability
    capture: Path
    live_embeddings: bool = False
    expected_records: int | None = None
    before_tasks: Callable[[bytes], None] | None = None
    request_ids: tuple[str, ...] = ()
    retain_capture_completion: Callable[[dict[str, object]], None] | None = None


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


def _restored_container_arguments(
    owner: str,
    vector_container: str,
    history: Path,
    guest_files: tuple[str, ...] = _GUEST_FILES,
) -> list[str]:
    """Use the same confined guest policy for restored application controls."""
    return [
        "create",
        "--label",
        owner,
        "--pull",
        "never",
        "--interactive",
        "--init",
        "--user",
        "65532:65532",
        "--read-only",
        "--network",
        f"container:{vector_container}",
        "--ipc",
        "none",
        "--log-driver",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--cgroupns",
        "private",
        "--cpus",
        "1",
        "--memory",
        "512m",
        "--memory-swap",
        "512m",
        "--pids-limit",
        "64",
        "--tmpfs",
        "/work:uid=65532,gid=65532,mode=0700,nosuid,nodev,noexec,size=16m",
        "--mount",
        f"type=bind,src={history},dst=/native",
        *[
            item
            for name in guest_files
            for item in (
                "--mount",
                f"type=bind,src={_QUALIFICATION / name},"
                f"dst=/qualification/runner/restored/{name},readonly",
            )
        ],
        "--env",
        "PYTHONPATH=/qualification",
        "--env",
        "MEM0_DIR=/work",
        "--env",
        "TMPDIR=/work",
        "--env",
        "MEM0_TELEMETRY=false",
        *[item for name in PROXY_VARIABLES for item in ("--env", f"{name}=")],
    ]


def _writable_history(history: Path) -> None:
    """Assign only the disposable SQLite directory to the mapped guest."""
    history.chmod(0o777)
    (history / "history.sqlite").chmod(0o666)


def qualify_protected_recall(
    image: str,
    vector_container: str,
    history: Path,
    collection: str,
    canary: Path,
    credential: Path,
    capture: Path,
) -> None:
    """Run the native authorization control with only the guest credential."""
    if not (
        IMAGE_ID.fullmatch(image)
        and CONTAINER_ID.fullmatch(vector_container)
        and history.is_absolute()
        and credential.is_absolute()
        and capture.is_absolute()
        and "," not in str(capture)
        and "," not in str(history)
        and "," not in str(credential)
        and "," not in str(_QUALIFICATION)
    ):
        raise ValueError(
            "Expected a verified image, native copy and credential"
        )
    _writable_history(history)
    owner = f"{OWNER_LABEL}={uuid4().hex}"
    try:
        created = _docker(
            [
                *_restored_container_arguments(
                    owner,
                    vector_container,
                    history,
                    (*_GUEST_FILES, "native_access.py"),
                ),
                "--mount",
                f"type=bind,src={credential},dst=/run/native-access,readonly",
                "--mount",
                f"type=bind,src={capture},dst={CAPTURE_SOCKET},readonly",
                "--env",
                f"MEMSCOPE_URL={CAPTURE_ORIGIN}",
                "--env",
                "MEMSCOPE_SDK_TOKEN",
                "--entrypoint",
                "/opt/target/.venv/bin/python",
                image,
                "-m",
                "runner.restored.native_access",
                collection,
                str(canary),
            ],
        )
        container = created.stdout.decode().strip()
        if not CONTAINER_ID.fullmatch(container):
            raise RuntimeError("Docker did not return a Runner container ID")
        executed = _docker(
            ["start", "--attach", container],
            timeout=_ATTEMPT_TIMEOUT,
            check=False,
        )
        if (
            executed.returncode != 0
            or executed.stdout != b"Protected native recall verified.\n"
        ):
            raise RuntimeError(
                "The restored guest did not qualify protected native recall: "
                f"{executed.stderr.decode(errors='replace')}"
            )
    finally:
        _remove(owner)


def run_restored(
    image: str,
    vector_container: str,
    history: Path,
    collection: str,
    native_scope: str,
    questions: tuple[str, ...],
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
        and "," not in str(_QUALIFICATION)
        and len(questions) in (1, 2)
    ):
        raise ValueError("Expected a verified image, native copy and workload")
    extra_mounts: list[str] = []
    if capabilities is not None:
        # The application receives only the attempt's SDK token.
        for mount, destination in (
            (capabilities.model.address, MODEL_SOCKET),
            (capabilities.capture, CAPTURE_SOCKET),
        ):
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
    _writable_history(history)
    owner = f"{OWNER_LABEL}={uuid4().hex}"
    reserved = capabilities.request_ids if capabilities is not None else ()
    if reserved and (
        len(reserved) != len(questions) or len(set(reserved)) != len(reserved)
    ):
        raise ValueError("Each approved task needs a distinct reserved request")
    request_ids = reserved or tuple(uuid4().hex for _ in questions)
    requests = b"".join(
        (
            json.dumps(task_frame(request, native_scope, question, index))
            + "\n"
        ).encode()
        for index, (request, question) in enumerate(
            zip(request_ids, questions, strict=True)
        )
    )
    workload_timeout = _LIVE_ATTEMPT_TIMEOUT + (len(questions) - 1) * 40
    try:
        created = _docker(
            [
                *_restored_container_arguments(
                    owner, vector_container, history
                ),
                *extra_mounts,
                "--entrypoint",
                "/opt/target/.venv/bin/python",
                image,
                "-m",
                "runner.restored.provider_entry",
                collection,
                str(canary),
                str(len(questions)),
                str(capabilities.expected_records or 0)
                if capabilities
                else "0",
                (
                    "control"
                    if capabilities is None
                    else "live-embedding"
                    if capabilities.live_embeddings
                    else "live"
                ),
                native_scope
                if capabilities and capabilities.before_tasks is not None
                else "",
            ],
            timeout=DOCKER_TIMEOUT,
        )
        container = created.stdout.decode().strip()
        if not CONTAINER_ID.fullmatch(container):
            raise RuntimeError("Docker did not return a Runner container ID")
        command = ["docker", "start", "--attach", "--interactive", container]
        if capabilities is not None and capabilities.before_tasks is not None:
            reply = _with_checkpoint(
                command, requests, capabilities.before_tasks, workload_timeout
            )
        else:
            reply = subprocess.run(
                command,
                input=requests,
                capture_output=True,
                timeout=workload_timeout if capabilities else _ATTEMPT_TIMEOUT,
                check=True,
            ).stdout
        completion: dict[str, object] = {}
        if capabilities is not None:
            reply, completion = split_capture_completion(
                reply, len(request_ids)
            )
            if capabilities.retain_capture_completion is not None:
                capabilities.retain_capture_completion(completion)
        results = tuple(
            RestoredResult(request_id, reply)
            for request_id, reply in zip(
                request_ids, correlate(reply, request_ids), strict=True
            )
        )
        return RestoredWorkload(results, completion)
    finally:
        if capabilities is not None:
            capabilities.model.interrupt()
        _remove(owner)


def task_frame(
    request: str, scope: str, question: str, index: int = 0
) -> dict[str, str]:
    """Use the same complete JSON Lines entry for admission and dispatch."""
    return {
        "request_id": request,
        "operation": "task",
        "task_id": f"restored-{index}",
        "history_id": scope,
        "session_id": f"restored-workload-{index}",
        "question": question,
    }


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
            assert process.stdout is not None
            verify(read_checkpoint(process.stdout, timeout=25))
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
