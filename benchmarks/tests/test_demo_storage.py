"""Verify cleanup only claims its own abandoned Docker projects."""

import fcntl
import subprocess
from pathlib import Path
from unittest.mock import patch

from benchmarks.runner.storage import Storage


def test_recovery_skips_a_live_project_and_retries_failed_cleanup(
    tmp_path: Path,
) -> None:
    """Leave active and unowned projects alone and recover a failed removal."""
    active = tmp_path / "memscope-walkthrough-aaaaaaaaaaaa"
    abandoned = tmp_path / "memscope-walkthrough-bbbbbbbbbbbb"
    unowned = tmp_path / "memscope-check-cccccccccccc"
    for record in (active, abandoned, unowned):
        record.touch()

    owner = Storage({})
    with (
        active.open("rb") as lock,
        patch.object(owner, "_compose") as compose,
        patch.object(owner, "_docker", return_value="") as docker,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX)
        compose.side_effect = subprocess.CalledProcessError(1, "docker compose")
        owner._recover(tmp_path)
        assert abandoned.exists()
        docker.assert_not_called()

        compose.side_effect = None
        compose.reset_mock()
        owner._recover(tmp_path)
        assert not abandoned.exists()
        assert active.exists() and unowned.exists()
        compose.assert_called_once()
        assert compose.call_args.args[:2] == (abandoned, "down")
