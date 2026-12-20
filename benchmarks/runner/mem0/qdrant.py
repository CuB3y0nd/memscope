"""Start an isolated native vector store and remove only its own resources."""

import os
import secrets
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen

import jwt
from benchmark_agent.memory.native_collections import entity_collection_name
from memscope_runner.docker import (
    CONTAINER_ID,
    OWNER_LABEL,
    docker,
    remove_attempt,
)

# The locked Qdrant release used by the native backend controls.
_IMAGE = (
    "qdrant/qdrant@sha256:"
    "688a2aad51c5d5321b475f797ba54d706c712988b80a20d4a56bc70b321f3649"
)
COLLECTION = "cold_copy_control"
_NATIVE_TIMEOUT = 35
COPY_BUDGET = 2 * 1024 * 1024 * 1024


def write_native_auth(scratch: Path) -> tuple[Path, str]:
    """Write a private disposable Qdrant signing configuration."""
    master = secrets.token_hex(32)
    service = scratch / "protected-qdrant.yaml"
    service.touch(mode=0o600)
    service.write_text(
        f"service:\n  api_key: {master}\n  jwt_rbac: true\n", encoding="utf-8"
    )
    return service, master


def issue_recall_credential(
    scratch: Path, master: str, *, seconds: int = 120
) -> Path:
    """Issue a short-lived token for the restored collections before guest launch."""
    credential = scratch / "native-access"
    credential.touch(mode=0o600)
    credential.write_text(
        jwt.encode(
            {
                "exp": int(time.time()) + seconds,
                "access": [
                    {"collection": name, "access": "rw"}
                    for name in (
                        COLLECTION,
                        entity_collection_name(COLLECTION),
                    )
                ],
            },
            master,
            algorithm="HS256",
        ),
        encoding="utf-8",
    )
    # Rootless Docker's guest UID needs read access to this per-copy token.
    # The 0700 scratch directory still excludes other host users.
    credential.chmod(0o444)
    return credential


def _storage_user() -> list[str]:
    """Keep bind-mounted scratch removable by its unprivileged host owner."""
    security = docker(
        ["info", "--format", "{{json .SecurityOptions}}"],
        timeout=_NATIVE_TIMEOUT,
    ).stdout.decode()
    if "name=rootless" in security:
        return []
    return ["--user", f"{os.getuid()}:{os.getgid()}"]


@contextmanager
def vector_store(
    state: Path,
    *,
    confined: bool = False,
    snapshot: Path | None = None,
    auth_config: Path | None = None,
) -> Iterator[tuple[str, int | None]]:
    """Start and stop one Qdrant with an independent bind-mounted tree."""
    name = f"memscope-cold-check-{uuid.uuid4().hex[:12]}"
    storage = state / "qdrant"
    storage.mkdir(exist_ok=True)
    network = (
        ["--pull", "never", "--network", "none", "--log-driver", "none"]
        if confined
        else ["--publish", "127.0.0.1::6333"]
    )
    if snapshot is not None and (
        (not confined and auth_config is None)
        or not snapshot.is_absolute()
        or "," in str(snapshot)
    ):
        raise ValueError(
            "Snapshot startup requires a confined or authenticated restore"
        )
    if auth_config is not None and (
        not auth_config.is_absolute() or "," in str(auth_config)
    ):
        raise ValueError(
            "Native authentication requires a private configuration file"
        )
    snapshot_mount = (
        [
            "--entrypoint",
            "/qdrant/qdrant",
            "--mount",
            f"type=bind,source={snapshot},dst=/approved.snapshot,readonly",
        ]
        if snapshot is not None
        else []
    )
    snapshot_args = (
        ["--snapshot", f"/approved.snapshot:{COLLECTION}"]
        if snapshot is not None
        else []
    )
    auth_mount = (
        [
            "--mount",
            f"type=bind,source={auth_config},dst=/runner-qdrant.yaml,readonly",
            *(
                []
                if snapshot is not None
                else ["--entrypoint", "/qdrant/qdrant"]
            ),
        ]
        if auth_config is not None
        else []
    )
    auth_args = (
        ["--config-path", "/runner-qdrant.yaml"]
        if auth_config is not None
        else []
    )
    owner = f"{OWNER_LABEL}={uuid.uuid4().hex}"
    try:
        # RootlessKit can race with another loopback port allocation.
        for retry in range(3):
            created = docker(
                [
                    "create",
                    *_storage_user(),
                    "--label",
                    owner,
                    "--name",
                    name,
                    *network,
                    "--env",
                    "QDRANT__TELEMETRY_DISABLED=true",
                    "--env",
                    "QDRANT__STORAGE__WAL__WAL_CAPACITY_MB=1",
                    "--env",
                    "QDRANT__STORAGE__SNAPSHOTS_PATH=/qdrant/storage/snapshots",
                    "--mount",
                    f"type=bind,source={storage},target=/qdrant/storage",
                    *snapshot_mount,
                    *auth_mount,
                    _IMAGE,
                    *snapshot_args,
                    *auth_args,
                ],
                timeout=_NATIVE_TIMEOUT,
            )
            container = created.stdout.decode().strip()
            if not CONTAINER_ID.fullmatch(container):
                raise RuntimeError(
                    "Docker did not return a Qdrant container ID"
                )
            try:
                docker(["start", container], timeout=_NATIVE_TIMEOUT)
            except subprocess.CalledProcessError as error:
                diagnostic = error.stderr.decode(errors="replace").strip()
                if (
                    confined
                    or retry == 2
                    or "address already in use" not in diagnostic
                ):
                    raise RuntimeError(
                        f"Unable to start the disposable Qdrant instance: {diagnostic}"
                    ) from error
                remove_attempt(owner)
            else:
                break
        try:
            if confined:
                yield container, None
                return
            port = int(
                docker(["port", container, "6333/tcp"])
                .stdout.decode()
                .strip()
                .rsplit(":", 1)[-1]
            )
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                try:
                    with urlopen(
                        f"http://127.0.0.1:{port}/readyz", timeout=0.6
                    ) as reply:
                        if reply.status == 200:
                            break
                except OSError:
                    time.sleep(0.10)
            else:
                raise RuntimeError("Qdrant did not become ready")
            yield container, port
        finally:
            # Complete writes before taking the cold cut.
            docker(["stop", "--time", "10", container])
    finally:
        # Create or start can time out after Docker has allocated the attempt.
        remove_attempt(owner)


def require_port(port: int | None) -> int:
    """Reject a confined store when an owner-side read requires loopback access."""
    if port is None:
        raise RuntimeError("The native copy control requires a loopback port")
    return port
