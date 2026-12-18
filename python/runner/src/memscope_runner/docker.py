"""Run bounded Docker commands and reconcile processes by per-attempt ownership."""

import re
import subprocess

DOCKER_TIMEOUT = 15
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


def docker(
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
    result = docker(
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


def remove_attempt(owner: str) -> None:
    """Remove the attempt's process tree and require an empty ownership query."""
    try:
        containers = _containers(owner)
        if len(containers) > 1 or any(
            not CONTAINER_ID.fullmatch(value) for value in containers
        ):
            raise RuntimeError("Ambiguous Runner container identity")
        if containers:
            docker(["rm", "--force", containers[0]])
        if _containers(owner):
            raise RuntimeError("A container still belongs to this attempt")
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        raise RuntimeError(
            f"Runner cleanup was not confirmed for {owner}"
        ) from error
