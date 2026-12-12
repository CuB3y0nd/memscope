"""Exercise an isolated restored Target through its ordinary process entry."""

import json
import subprocess
from pathlib import Path
from uuid import uuid4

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
_PROVIDER_ENTRY = Path(__file__).with_name("provider_entry.py").resolve()


def run_restored(
    image: str,
    vector_container: str,
    history: Path,
    collection: str,
    native_scope: str,
    questions: tuple[str, ...],
    canary: Path,
) -> tuple[dict[str, object], ...]:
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
        and "," not in str(_PROVIDER_ENTRY)
        and len(questions) in (1, 2)
    ):
        raise ValueError("Expected a verified image, native copy and workload")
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
                "--mount",
                f"type=bind,src={_PROVIDER_ENTRY},dst=/probe.py,readonly",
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
                "/probe.py",
                collection,
                str(canary),
                str(len(questions)),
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
            timeout=_ATTEMPT_TIMEOUT,
            check=True,
        )
        return correlate(result.stdout, request_ids)
    finally:
        _remove(owner)
