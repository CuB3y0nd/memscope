"""Hold the normal application input until its startup state is read back."""

import json
import os
import select
import subprocess
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO
from urllib.request import Request, urlopen

MAX_CHECKPOINT_BYTES = 8 * 1024 * 1024
CHECKPOINT_FILE = "before-tasks.json"


@contextmanager
def ready_application(
    command: list[str],
    *,
    directory: Path | None = None,
    environment: Mapping[str, str] | None = None,
    stderr: BinaryIO | None = None,
) -> Iterator[subprocess.Popen[bytes]]:
    """Wait for native application startup before observing or releasing input.

    The separate readiness descriptor carries one fixed byte. Standard streams
    remain available for the application protocol and its diagnostics.
    """
    read, write = os.pipe()
    try:
        with subprocess.Popen(
            [*command, "--ready-fd", str(write)],
            cwd=directory,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
            pass_fds=(write,),
        ) as child:
            os.close(write)
            write = -1
            try:
                if (
                    not select.select([read], [], [], 10)[0]
                    or os.read(read, 1) != b"1"
                ):
                    raise RuntimeError(
                        "The application did not reach task-entry readiness"
                    )
                yield child
            finally:
                if child.poll() is None:
                    with suppress(ProcessLookupError):
                        child.kill()
    finally:
        os.close(read)
        if write >= 0:
            os.close(write)


def run_after_checkpoint(
    command: list[str],
    task: Callable[[], bytes],
    capture: Callable[[], None],
    timeout: int,
    forward: Callable[[bytes], object] | None = None,
) -> int:
    """Capture initialized state before passing the exact restored task."""
    with ready_application(command) as child:
        capture()
        reply, _ = child.communicate(task(), timeout=timeout)
        if forward is not None:
            forward(reply)
        return child.returncode


def capture_checkpoint(
    collection: str, scope: str, count: int
) -> dict[str, object]:
    """Read the entire isolated Qdrant collection without a semantic search."""
    request = Request(
        f"http://127.0.0.1:6333/collections/{collection}/points/scroll",
        data=json.dumps(
            {"limit": count + 1, "with_payload": True, "with_vector": True}
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=3) as response:
        data = response.read(MAX_CHECKPOINT_BYTES + 1)
    if len(data) > MAX_CHECKPOINT_BYTES:
        raise ValueError("The isolated inventory exceeds the checkpoint budget")
    result = json.loads(data)["result"]
    points = result["points"]
    identifiers = {point["id"] for point in points}
    if (
        len(points) != count
        or len(identifiers) != count
        or result["next_page_offset"] is not None
        or any(
            point["payload"].get("user_id") != scope
            or point["payload"].get("history_id") != scope
            for point in points
        )
    ):
        raise ValueError(
            "The isolated inventory does not match the approved scope and count"
        )
    return {
        "collection": collection,
        "captured_at": datetime.now(UTC).isoformat(),
        "points": points,
    }
