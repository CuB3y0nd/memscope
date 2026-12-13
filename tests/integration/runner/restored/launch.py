"""Exercise an isolated restored Target through its ordinary process entry."""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from runner.gateway import MODEL_SOCKET, ModelCapability
from runner.restored.capture_socket import CAPTURE_SOCKET
from runner.restored.responses import correlate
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
_GUEST_FILES = ("provider_entry.py", "capture_socket.py", "checkpoint.py")


@dataclass(frozen=True)
class RestoredCapabilities:
    """Attempt-scoped read-only sockets and generated SDK settings."""

    model: ModelCapability
    capture: Path
    configuration: Path
    live_embeddings: bool = False
    expected_records: int | None = None
    capture_before_tasks: bool = False


@dataclass(frozen=True)
class RestoredResult:
    """An ordered application reply with its Worker-assigned request identity."""

    request_id: str
    result: dict[str, object]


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
) -> tuple[RestoredResult, ...]:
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
        # Only the ambient test-write grants named in this generated SDK
        # config enter the guest. Credentials never appear in Docker argv.
        for mount, destination in (
            (capabilities.model.address, MODEL_SOCKET),
            (capabilities.capture, CAPTURE_SOCKET),
            (capabilities.configuration, "/qualification/memscope-sdk.toml"),
        ):
            if not mount.is_absolute() or "," in str(mount):
                raise ValueError("Expected an exact restricted mount path")
            extra_mounts.extend(
                ("--mount", f"type=bind,src={mount},dst={destination},readonly")
            )
        extra_mounts.extend(
            (
                "--env",
                "MEMSCOPE_CONFIG=/qualification/memscope-sdk.toml",
                "--env",
                "TEST_EXECUTION_TOKEN",
                "--env",
                "TEST_BACKEND_TOKEN",
            )
        )
    # Only this disposable mount is writable by the mapped guest identity.
    history.chmod(0o777)
    (history / "history.sqlite").chmod(0o666)
    owner = f"{OWNER_LABEL}={uuid4().hex}"
    request_ids = tuple(uuid4().hex for _ in questions)
    requests = b"".join(
        (
            json.dumps(
                {
                    "request_id": request,
                    "operation": "task",
                    "task_id": f"restored-{index}",
                    "history_id": native_scope,
                    "session_id": "restored-workload",
                    "question": question,
                }
            )
            + "\n"
        ).encode()
        for index, (request, question) in enumerate(
            zip(request_ids, questions, strict=True)
        )
    )
    try:
        created = _docker(
            [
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
                    for name in _GUEST_FILES
                    for item in (
                        "--mount",
                        f"type=bind,src={_QUALIFICATION / name},"
                        f"dst=/qualification/runner/restored/{name},readonly",
                    )
                ],
                *extra_mounts,
                "--env",
                "PYTHONPATH=/qualification",
                "--env",
                "MEM0_DIR=/work",
                "--env",
                "MEM0_TELEMETRY=false",
                *[
                    item
                    for name in PROXY_VARIABLES
                    for item in ("--env", f"{name}=")
                ],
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
                if capabilities and capabilities.capture_before_tasks
                else "",
            ],
            timeout=DOCKER_TIMEOUT,
        )
        container = created.stdout.decode().strip()
        if not CONTAINER_ID.fullmatch(container):
            raise RuntimeError("Docker did not return a Runner container ID")
        result = subprocess.run(
            ["docker", "start", "--attach", "--interactive", container],
            input=requests,
            capture_output=True,
            timeout=_LIVE_ATTEMPT_TIMEOUT if capabilities else _ATTEMPT_TIMEOUT,
            check=True,
        )
        return tuple(
            RestoredResult(request_id, reply)
            for request_id, reply in zip(
                request_ids, correlate(result.stdout, request_ids), strict=True
            )
        )
    finally:
        if capabilities is not None:
            capabilities.model.interrupt()
        _remove(owner)
