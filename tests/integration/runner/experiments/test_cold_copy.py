"""Verify that a cold-copy Qdrant attempt cleans up ambiguous startup."""

import os
import subprocess
from pathlib import Path

import pytest

from benchmarks.runner.mem0.qdrant import _storage_user, vector_store

_CONTAINER = "b" * 64


def test_maps_disposable_storage_to_the_host_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Docker Desktop must not leave root-owned files in host scratch space."""
    monkeypatch.setattr(os, "getuid", lambda: 1000)
    monkeypatch.setattr(os, "getgid", lambda: 1001)

    def docker(command: list[str], **_options: object) -> object:
        assert command[:1] == ["info"]
        return subprocess.CompletedProcess(
            command, 0, stdout=b'["name=seccomp"]'
        )

    monkeypatch.setattr("benchmarks.runner.mem0.qdrant.docker", docker)
    assert _storage_user() == ["--user", "1000:1001"]


def test_keeps_rootless_storage_owned_by_the_host_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rootless container root already maps to the host scratch owner."""
    monkeypatch.setattr(os, "getuid", lambda: 1000)
    monkeypatch.setattr(os, "getgid", lambda: 1001)

    def docker(command: list[str], **_options: object) -> object:
        return subprocess.CompletedProcess(
            command, 0, stdout=b'["name=rootless"]'
        )

    monkeypatch.setattr("benchmarks.runner.mem0.qdrant.docker", docker)
    assert _storage_user() == []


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
        if command[1] == "info":
            return subprocess.CompletedProcess(
                command, 0, stdout=b'["name=rootless"]'
            )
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
        vector_store(tmp_path, confined=True),
    ):
        pytest.fail("An unconfirmed start cannot yield a native dependency")
    assert not allocated
