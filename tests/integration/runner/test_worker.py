"""Exercise the Runner isolation preflight at the Docker process boundary."""

import subprocess
from collections.abc import Callable
from threading import Event
from typing import Literal

import pytest

from runner.worker import run_fixture

CONTAINER = "b" * 64
IMAGE = "sha256:" + "a" * 64


class Docker:
    """Model only the dedicated container's lifecycle and failure responses."""

    def __init__(
        self,
        *,
        start: Literal[
            "completed", "failed", "timed_out", "interrupted"
        ] = "completed",
        fail_create: bool = False,
        fail_cleanup: bool = False,
        before_removal: Callable[[], None] | None = None,
    ) -> None:
        """Select the native start and cleanup behavior for this test."""
        self.start = start
        self.fail_create = fail_create
        self.fail_cleanup = fail_cleanup
        self.before_removal = before_removal
        self.exists = False

    def run(
        self, command: list[str], **options: object
    ) -> subprocess.CompletedProcess[bytes]:
        """Observe create, start, and verified removal of one container."""
        assert command[0] == "docker"
        if command[1] == "create":
            self.exists = True
            if self.fail_create:
                raise subprocess.TimeoutExpired(command, 15)
            return subprocess.CompletedProcess(
                command, 0, stdout=f"{CONTAINER}\n".encode(), stderr=b""
            )
        if command[1] == "start":
            assert self.exists
            if self.start == "interrupted":
                raise KeyboardInterrupt
            if self.start == "timed_out":
                raise subprocess.TimeoutExpired(
                    command, 3, output=b"entry started\n"
                )
            if self.start == "failed":
                return subprocess.CompletedProcess(
                    command,
                    7,
                    stdout=b"entry started\n",
                    stderr=b"fixture error\n",
                )
            return subprocess.CompletedProcess(
                command, 0, stdout=b"entry completed\n", stderr=b""
            )
        if command[1:3] == ["container", "ls"]:
            return subprocess.CompletedProcess(
                command,
                0,
                stdout=f"{CONTAINER}\n".encode() if self.exists else b"",
                stderr=b"",
            )
        if command[1:3] == ["rm", "--force"]:
            assert command[3] == CONTAINER
            if self.before_removal is not None:
                self.before_removal()
            self.exists = self.fail_cleanup
            return subprocess.CompletedProcess(
                command, 0, stdout=b"", stderr=b""
            )
        raise AssertionError(f"Unexpected Docker operation {command[1]}")


@pytest.mark.parametrize(
    ("start", "stdout", "exit_code"),
    [
        ("completed", b"entry completed\n", 0),
        ("failed", b"entry started\n", 7),
        ("timed_out", b"entry started\n", None),
    ],
)
def test_reports_the_outcome_after_verified_cleanup(
    monkeypatch: pytest.MonkeyPatch,
    start: Literal["completed", "failed", "timed_out"],
    stdout: bytes,
    exit_code: int | None,
) -> None:
    """Preserve the exit or deadline evidence and remove the task's container."""
    docker = Docker(start=start)
    monkeypatch.setattr(subprocess, "run", docker.run)

    result = run_fixture(IMAGE, "hold" if start == "timed_out" else "complete")

    assert result.outcome == start
    assert result.stdout == stdout
    assert result.exit_code == exit_code
    assert not docker.exists


def test_cleans_up_when_create_times_out_after_allocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Recover a dedicated container even if create returned no identifier."""
    docker = Docker(fail_create=True)
    monkeypatch.setattr(subprocess, "run", docker.run)

    with pytest.raises(subprocess.TimeoutExpired):
        run_fixture(IMAGE, "complete")

    assert not docker.exists


def test_does_not_report_success_if_container_remains(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Report uncertain disposal even after a successful Docker removal response."""
    docker = Docker(fail_cleanup=True)
    monkeypatch.setattr(subprocess, "run", docker.run)

    with pytest.raises(RuntimeError, match="cleanup was not confirmed"):
        run_fixture(IMAGE, "complete")


def test_cleans_up_before_propagating_interrupt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dispose of the launched container when an operator interrupts the probe."""
    docker = Docker(start="interrupted")
    monkeypatch.setattr(subprocess, "run", docker.run)

    with pytest.raises(KeyboardInterrupt):
        run_fixture(IMAGE, "complete")

    assert not docker.exists


def test_deadline_signal_reaches_local_io_before_waiting_for_removal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep slow Docker cleanup from extending the local capability lifetime."""
    interrupted = Event()

    def await_interrupt() -> None:
        assert interrupted.wait(timeout=1), (
            "Local I/O is still active during removal"
        )

    docker = Docker(start="timed_out", before_removal=await_interrupt)
    monkeypatch.setattr(subprocess, "run", docker.run)

    result = run_fixture(IMAGE, "hold", on_deadline=interrupted.set)

    assert result.outcome == "timed_out"
    assert not docker.exists
