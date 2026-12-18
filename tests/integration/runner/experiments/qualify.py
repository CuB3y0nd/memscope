"""Qualify exact native recall on an independently created test copy."""

from pathlib import Path
from uuid import uuid4

from memscope_runner.docker import (
    CONTAINER_ID,
    IMAGE_ID,
    OWNER_LABEL,
    docker,
    remove_attempt,
)

from benchmarks.runner.restored.capture_socket import (
    CAPTURE_ORIGIN,
    CAPTURE_SOCKET,
)
from benchmarks.runner.restored.container import (
    container_arguments,
    prepare_history,
)

_PROBE = Path(__file__).resolve().with_name("native_access.py")
_ATTEMPT_TIMEOUT = 55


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
        and "," not in str(_PROBE)
    ):
        raise ValueError(
            "Expected a verified image, native copy and credential"
        )
    prepare_history(history)
    owner = f"{OWNER_LABEL}={uuid4().hex}"
    try:
        created = docker(
            [
                *container_arguments(owner, vector_container, history),
                "--mount",
                f"type=bind,src={_PROBE},dst=/qualification/native_access.py,readonly",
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
                "native_access",
                collection,
                str(canary),
            ],
        )
        container = created.stdout.decode().strip()
        if not CONTAINER_ID.fullmatch(container):
            raise RuntimeError("Docker did not return a Runner container ID")
        executed = docker(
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
        remove_attempt(owner)
