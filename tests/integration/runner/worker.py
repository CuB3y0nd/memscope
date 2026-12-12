"""Launch a fixed offline fixture in a disposable Runner container."""

import re
import subprocess
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from runner.gateway import MODEL_SOCKET

type Fixture = Literal["complete", "hold", "gateway", "gateway-deadline"]
type Outcome = Literal["completed", "failed", "timed_out"]

DOCKER_TIMEOUT = 15
EXECUTION_DEADLINE = 3
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
CONTAINER_ID = re.compile(r"[0-9a-f]{64}")
OWNER_LABEL = "org.memscope.runner.preflight"
PROXY_VARIABLES = (
    "ALL_PROXY",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "all_proxy",
    "http_proxy",
    "https_proxy",
    "no_proxy",
)


@dataclass(frozen=True)
class Attempt:
    """Observed fixture outcome returned after the container is removed."""

    outcome: Outcome
    exit_code: int | None
    stdout: bytes
    stderr: bytes


def _docker(
    arguments: list[str], *, timeout: int = DOCKER_TIMEOUT, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    """Bound the lifetime of a local Docker client and capture its diagnostics."""
    return subprocess.run(
        ["docker", *arguments],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=check,
    )


def _containers(owner: str) -> list[str]:
    """Find containers belonging only to one freshly allocated attempt."""
    result = _docker(
        [
            "container",
            "ls",
            "--all",
            "--quiet",
            "--no-trunc",
            "--filter",
            f"label={owner}",
        ]
    )
    return result.stdout.decode().splitlines()


def _remove(owner: str) -> None:
    """Remove the attempt's process tree and require an empty ownership query."""
    try:
        containers = _containers(owner)
        if len(containers) > 1 or any(
            not CONTAINER_ID.fullmatch(value) for value in containers
        ):
            raise RuntimeError("Ambiguous Runner container identity")
        if containers:
            _docker(["rm", "--force", containers[0]])
        if _containers(owner):
            raise RuntimeError("A container still belongs to this attempt")
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        raise RuntimeError(
            f"Runner cleanup was not confirmed for {owner}"
        ) from error


def run_fixture(
    image: str,
    fixture: Fixture,
    *,
    model_socket: Path | None = None,
    on_deadline: Callable[[], None] | None = None,
) -> Attempt:
    """Run the baked-in control with the offline policy and bounded lifetime.

    Args:
        image: Local immutable image ID of the approved control build.
        fixture: Registered offline or direct-answer fixture.
        model_socket: Host-owned model capability, required for the answer check.
        on_deadline: Prompt local interruption signal sent before waiting for
            Docker removal. The callback must not wait for resource teardown.

    Returns:
        The observed process outcome and captured diagnostics. A timeout
        includes the output received before terminating the container.

    Raises:
        ValueError: The image reference or fixed fixture mode is invalid.
        RuntimeError: The container identity or cleanup could not be verified.
        OSError: The local Docker client could not start.
        subprocess.SubprocessError: The local Docker setup failed or timed out.
    """
    if not IMAGE_ID.fullmatch(image) or fixture not in (
        "complete",
        "hold",
        "gateway",
        "gateway-deadline",
    ):
        raise ValueError("Expected an immutable image and a registered fixture")
    if (fixture in ("gateway", "gateway-deadline")) != (
        model_socket is not None
    ):
        raise ValueError("Only model gateway fixtures require a model socket")
    mounts = []
    if model_socket is not None:
        if (
            not model_socket.is_absolute()
            or not model_socket.is_socket()
            or "," in str(model_socket)
        ):
            raise ValueError("Expected a private model gateway socket")
        mounts = [
            "--mount",
            f"type=bind,src={model_socket},dst={MODEL_SOCKET},readonly",
        ]

    owner = f"{OWNER_LABEL}={uuid.uuid4().hex}"
    timeout = {
        "complete": DOCKER_TIMEOUT,
        "hold": EXECUTION_DEADLINE,
        "gateway": 50,
        "gateway-deadline": EXECUTION_DEADLINE,
    }[fixture]
    with TemporaryDirectory(prefix="memscope-runner-preflight-") as scratch:
        canary = Path(scratch) / "host-only"
        canary.touch()
        try:
            created = _docker(
                [
                    "create",
                    "--label",
                    owner,
                    "--pull",
                    "never",
                    "--init",
                    "--user",
                    "65532:65532",
                    "--read-only",
                    "--network",
                    "none",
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
                    "128m",
                    "--memory-swap",
                    "128m",
                    "--pids-limit",
                    "32",
                    "--tmpfs",
                    "/work:uid=65532,gid=65532,mode=0700,nosuid,nodev,noexec,size=16m",
                    *mounts,
                    *[
                        argument
                        for name in PROXY_VARIABLES
                        for argument in ("--env", f"{name}=")
                    ],
                    image,
                    fixture,
                    str(canary),
                ]
            )
            container = created.stdout.decode().strip()
            if not CONTAINER_ID.fullmatch(container):
                raise RuntimeError(
                    "Docker did not return a Runner container ID"
                )
            try:
                result = _docker(
                    ["start", "--attach", container],
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as error:
                if on_deadline is not None:
                    on_deadline()
                return Attempt(
                    "timed_out", None, error.stdout or b"", error.stderr or b""
                )
            outcome: Outcome = (
                "completed" if result.returncode == 0 else "failed"
            )
            return Attempt(
                outcome, result.returncode, result.stdout, result.stderr
            )
        finally:
            _remove(owner)
