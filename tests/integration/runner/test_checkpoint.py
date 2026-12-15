"""Verify that the ordinary process cannot handle a task before its checkpoint."""

import subprocess
import sys
from pathlib import Path

import pytest

from runner.restored.checkpoint import run_after_checkpoint

_CHILD = """\
import os
import sys
from pathlib import Path
with os.fdopen(int(sys.argv[-1]), "wb") as ready:
    ready.write(b"1")
task = sys.stdin.buffer.read()
if task:
    Path(sys.argv[1]).write_bytes(task)
"""


@pytest.mark.parametrize("qualified", [True, False])
def test_only_dispatches_after_the_state_capture(
    tmp_path: Path, qualified: bool
) -> None:
    """A failed native readback leaves the ordinary task unread."""
    delivered = tmp_path / "delivered"
    command = [sys.executable, "-c", _CHILD, str(delivered)]

    def capture() -> None:
        assert not delivered.exists()
        if not qualified:
            raise ValueError("No verified inventory")

    if qualified:
        assert (
            run_after_checkpoint(command, lambda: b"task\n", capture, timeout=5)
            == 0
        )
        assert delivered.read_bytes() == b"task\n"
    else:
        with pytest.raises(ValueError, match="No verified inventory"):
            run_after_checkpoint(command, lambda: b"task\n", capture, timeout=5)
        assert not delivered.exists()


def test_rejects_unexpected_reply_during_checkpoint_admission(
    tmp_path: Path,
) -> None:
    """The owning launcher accepts only one supervisor frame before release."""
    from runner.restored.checkpoint import read_checkpoint

    frames = tmp_path / "frames"
    frames.write_bytes(b'{"points":[]}\n{"unexpected":"task reply"}\n')
    with (
        frames.open("rb") as stream,
        pytest.raises(ValueError, match="response bytes"),
    ):
        read_checkpoint(stream, timeout=1)


def test_retains_startup_failure_before_any_task_is_released() -> None:
    """An early exit must not hide its diagnostic behind a missing checkpoint."""
    from runner.restored.launch import _with_checkpoint

    command = [sys.executable, "-c", "raise SystemExit('store unavailable')"]

    def unexpected_frame(_: bytes) -> None:
        pytest.fail("A failed startup must not send a checkpoint")

    with pytest.raises(subprocess.CalledProcessError) as failure:
        _with_checkpoint(command, b"private task", unexpected_frame, timeout=5)
    assert failure.value.stderr == b"store unavailable\n"
