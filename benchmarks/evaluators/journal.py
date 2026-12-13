"""Call Core through the local, independently authorized Journal owner."""

import json
import os
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

from benchmarks.inputs.json_fields import record


def spec(
    binary: Path, *arguments: str, data: dict[str, object] | None = None
) -> dict[str, object]:
    """Run a bounded owner operation without forwarding other credentials.

    Raises:
        ValueError: The owner connection or approved Core operation is unavailable.
        subprocess.TimeoutExpired: The local operation missed its deadline.
    """
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise ValueError("Set the owning Journal connection in DATABASE_URL")
    result = subprocess.run(
        [str(binary.resolve()), "spec", *arguments],
        env={"DATABASE_URL": url},
        input=None if data is None else json.dumps(data, ensure_ascii=False),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if result.returncode:
        raise ValueError(f"Core rejected or could not execute {arguments[0]}")
    return record(json.loads(result.stdout))


def save_private(path: Path, value: dict[str, object]) -> None:
    """Write an independent evaluator artifact to a new owner-only file."""
    with NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8"
    ) as output:
        json.dump(value, output, ensure_ascii=False)
        output.write("\n")
        output.flush()
        os.link(output.name, path)
