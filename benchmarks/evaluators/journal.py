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


def dispatch(
    binary: Path,
    service: str,
    request: object,
    *,
    database: str | None = None,
    connections: dict[str, str] | None = None,
) -> dict[str, object]:
    """Send one bounded request to Core with only the required owner grants.

    Interrupted operations must be reconciled against their retained receipts.
    Never replay a lost write by retrying the process.
    """
    url = database or os.environ.get("DATABASE_URL")
    if not url:
        raise ValueError("Missing owner connection for the private worker")
    result = subprocess.run(
        [binary.resolve()],
        env={"DATABASE_URL": url, **(connections or {})},
        input=json.dumps(
            {"service": service, "request": request}, ensure_ascii=False
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode:
        raise ValueError(
            f"Core rejected {service}: {result.stderr.strip()[-512:]}"
        )
    return record(json.loads(result.stdout))


def check(
    binary: Path, method: str, data: object, *, database: str | None = None
) -> dict[str, object]:
    """Submit only the selected evaluator operation to the local Journal."""
    return dispatch(
        binary, "check", {"method": method, "params": data}, database=database
    )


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
