"""Call Core through the local, independently authorized Journal owner."""

import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO

from benchmarks.inputs.json_fields import record


def spec(
    binary: Path, *arguments: str, data: dict[str, object] | None = None
) -> dict[str, object]:
    """Apply one retained specification workflow through its owning Journal."""
    section = "spec" if arguments[0] == "approve" else "check"
    return _owner(binary, section, arguments, data)


def check(
    binary: Path, *arguments: str, data: dict[str, object] | None = None
) -> dict[str, object]:
    """Submit or read a registered check through its owning Journal."""
    return _owner(binary, "check", arguments, data)


def _owner(
    binary: Path,
    section: str,
    arguments: tuple[str, ...],
    data: dict[str, object] | None,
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
        [str(binary.resolve()), section, *arguments],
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


@contextmanager
def private_output(path: Path) -> Iterator[IO[str]]:
    """Open an owner-only staging file and publish it after a successful write."""
    with NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8"
    ) as output:
        yield output.file
        output.flush()
        os.link(output.name, path)


def save_private(path: Path, value: dict[str, object]) -> None:
    """Write an independent evaluator artifact to a new owner-only file."""
    with private_output(path) as output:
        json.dump(value, output, ensure_ascii=False)
        output.write("\n")
