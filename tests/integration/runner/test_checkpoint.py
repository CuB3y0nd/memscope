"""Verify that the ordinary process cannot handle a task before its checkpoint."""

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
        assert run_after_checkpoint(command, b"task\n", capture, timeout=5) == 0
        assert delivered.read_bytes() == b"task\n"
    else:
        with pytest.raises(ValueError, match="No verified inventory"):
            run_after_checkpoint(command, b"task\n", capture, timeout=5)
        assert not delivered.exists()
