"""Call Core through the local, independently authorized Journal owner."""

import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO

from memscope_runner.fields import record, text

WORKER = Path(os.environ.get("MEMSCOPE_WORKER", "target/debug/memscope-worker"))


def read(path: Path) -> dict[str, object]:
    """Read a single object from a local owner artifact."""
    return record(json.loads(path.read_bytes()))


def dispatch(
    binary: Path,
    service: str,
    request: object,
    *,
    database: str | None = None,
    connections: dict[str, str] | None = None,
    directory: Path | None = None,
    timeout: int = 30,
) -> dict[str, object]:
    """Send one bounded request to Core with only the required owner grants.

    Interrupted operations must be reconciled against their retained receipts.
    Never replay a lost write by retrying the process.
    """
    detached = (
        service == "codex" and record(request).get("kind") == "evaluation"
    )
    url = None if detached else database or os.environ.get("DATABASE_URL")
    if not url and not detached:
        raise ValueError("Missing owner connection for the private worker")
    result = subprocess.run(
        [binary.resolve()],
        cwd=directory,
        env={**({"DATABASE_URL": url} if url else {}), **(connections or {})},
        input=json.dumps(
            {"service": service, "request": request}, ensure_ascii=False
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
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


def settle(
    binary: Path,
    job: str,
    verification: dict[str, object],
    output: Path,
    *,
    report: dict[str, object] | None = None,
    database: str | None = None,
) -> dict[str, object]:
    """Preserve the committed receipt even if the independent readback fails."""
    report = report or {}
    with private_output(output) as receipt:
        verified = check(
            binary,
            "verify",
            {"job_id": job, "decision": verification},
            database=database,
        )
        json.dump(
            {**report, "verification": verification, "result": verified},
            receipt,
            ensure_ascii=False,
        )
        receipt.write("\n")
    stored = check(
        binary, "read", text(verified["check_id"]), database=database
    )
    if stored != verified:
        raise ValueError("The stored check differs from the verified result")

    return stored
