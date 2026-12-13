"""Invoke the actual local snapshot administrator command in tests."""

import json
import os
import subprocess
from pathlib import Path

from transport.http import WireObject

ROOT = Path(__file__).resolve().parents[4]


def import_snapshot(
    directory: Path, manifest: WireObject, error: str | None = None
) -> WireObject:
    """Invoke the local admin command and assert its receipt or expected failure."""
    path = directory / "journal-import.json"
    path.write_text(json.dumps(manifest))
    result = subprocess.run(
        [
            os.environ.get("MEMSCOPE_CLI", str(ROOT / "target/debug/memscope")),
            "snapshot",
            "import",
            "--manifest",
            path,
            "--artifact-dir",
            directory,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if error is not None:
        assert result.returncode == 1 and error in result.stderr, result.stderr
        return {}
    assert result.returncode == 0, result.stderr
    receipt: WireObject = json.loads(result.stdout)
    return receipt
