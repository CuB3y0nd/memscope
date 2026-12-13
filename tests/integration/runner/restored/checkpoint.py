"""Hold the normal application input until its startup state is read back."""

import json
import os
import select
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

MAX_CHECKPOINT_BYTES = 8 * 1024 * 1024
CHECKPOINT_FILE = "before-tasks.json"


def run_after_checkpoint(
    command: list[str], task: bytes, capture: Callable[[], None], timeout: int
) -> int:
    """Wait for application readiness and capture state before releasing input.

    The ready descriptor carries one fixed byte. The actual application stdout
    and stderr still use their normal destinations. A failed observation closes
    the process without forwarding the task.
    """
    read, write = os.pipe()
    try:
        with subprocess.Popen(
            [*command, "--ready-fd", str(write)],
            stdin=subprocess.PIPE,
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
                capture()
                child.communicate(task, timeout=timeout)
                return child.returncode
            finally:
                if child.poll() is None:
                    child.kill()
    finally:
        os.close(read)
        if write >= 0:
            os.close(write)


def capture_checkpoint(
    collection: str, scope: str, count: int, directory: Path
) -> None:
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
    with (directory / CHECKPOINT_FILE).open("x", encoding="utf-8") as output:
        json.dump(
            {
                "collection": collection,
                "captured_at": datetime.now(UTC).isoformat(),
                "points": points,
            },
            output,
            ensure_ascii=False,
        )
