"""Use the owner command to register one exact native snapshot."""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

type WireObject = dict[str, Any]


def import_snapshot(directory: Path, manifest: WireObject) -> WireObject:
    """Return the Journal receipt only after the full snapshot is accepted."""
    path = directory / "journal-import.json"
    path.write_text(json.dumps(manifest))
    result = subprocess.run(
        [
            os.environ["MEMSCOPE_CLI"],
            "snapshot",
            "import",
            "--manifest",
            path,
            "--artifact-dir",
            directory,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    receipt: WireObject = json.loads(result.stdout)
    return receipt
