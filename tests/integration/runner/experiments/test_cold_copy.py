"""Verify that a cold-copy Qdrant attempt cleans up ambiguous startup."""

import subprocess
from pathlib import Path

import pytest

from runner.experiments.cold_copy import _vector_store

_CONTAINER = "b" * 64


@pytest.mark.parametrize("timeout_operation", ["create", "start"])
def test_cleans_up_qdrant_when_docker_startup_times_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, timeout_operation: str
) -> None:
    """Remove only the allocated attempt when Docker does not return normally."""
    owned: str | None = None
    allocated = False

    def docker(
        command: list[str], **_options: object
    ) -> subprocess.CompletedProcess[bytes]:
        nonlocal owned, allocated
        assert command[0] == "docker"
        if command[1] == "create":
            owned = command[command.index("--label") + 1]
            allocated = True
            if timeout_operation == "create":
                raise subprocess.TimeoutExpired(command, 35)
            return subprocess.CompletedProcess(
                command, 0, stdout=f"{_CONTAINER}\n".encode()
            )
        if command[1] == "start":
            assert command[2:] == [_CONTAINER]
            raise subprocess.TimeoutExpired(command, 35)
        if command[1:3] == ["container", "ls"]:
            assert command[-1] == f"label={owned}"
            return subprocess.CompletedProcess(
                command, 0, stdout=_CONTAINER.encode() if allocated else b""
            )
        if command[1:] == ["rm", "--force", _CONTAINER]:
            allocated = False
            return subprocess.CompletedProcess(command, 0, stdout=b"")
        raise AssertionError(f"Unexpected Docker operation {command[1:]}")

    monkeypatch.setattr(subprocess, "run", docker)
    with (
        pytest.raises(subprocess.TimeoutExpired),
        _vector_store(tmp_path, confined=True),
    ):
        pytest.fail("An unconfirmed start cannot yield a native dependency")
    assert not allocated
