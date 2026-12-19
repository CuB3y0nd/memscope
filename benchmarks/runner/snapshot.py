"""Use the private worker to register one exact native snapshot."""

import json
import os
from pathlib import Path
from typing import Any

from benchmarks.evaluators.journal import dispatch

type WireObject = dict[str, Any]


def import_snapshot(directory: Path, manifest: WireObject) -> WireObject:
    """Return the Journal receipt only after the full snapshot is accepted."""
    path = directory / "journal-import.json"
    path.write_text(json.dumps(manifest))
    return dispatch(
        Path(os.environ["MEMSCOPE_WORKER"]),
        "snapshot",
        {"directory": str(directory), "manifest": manifest},
    )
