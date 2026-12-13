"""Hold the normal application input until its startup state is read back."""

import json
import os
import select
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from time import monotonic
from typing import IO
from urllib.request import Request, urlopen

MAX_CHECKPOINT_BYTES = 8 * 1024 * 1024
CHECKPOINT_FILE = "before-tasks.json"


def run_after_checkpoint(
    command: list[str],
    task: Callable[[], bytes],
    capture: Callable[[], None],
    timeout: int,
    forward: Callable[[bytes], object] | None = None,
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
            stdout=subprocess.PIPE,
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
                reply, _ = child.communicate(task(), timeout=timeout)
                if forward is not None:
                    forward(reply)
                return child.returncode
            finally:
                if child.poll() is None:
                    child.kill()
    finally:
        os.close(read)
        if write >= 0:
            os.close(write)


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


def read_checkpoint(stream: IO[bytes], timeout: int) -> bytes:
    """Read one bounded supervisor frame before the owner sends input."""
    end = monotonic() + timeout
    frame = bytearray()
    while len(frame) < MAX_CHECKPOINT_BYTES + 1:
        remaining = end - monotonic()
        if remaining <= 0 or not select.select([stream], [], [], remaining)[0]:
            raise TimeoutError(
                "The restored process did not send its checkpoint"
            )
        chunk = os.read(
            stream.fileno(), min(65536, MAX_CHECKPOINT_BYTES + 1 - len(frame))
        )
        if not chunk:
            raise ValueError(
                "The restored process ended before reporting its checkpoint"
            )
        frame.extend(chunk)
        if b"\n" in chunk:
            if (
                len(frame) <= MAX_CHECKPOINT_BYTES + 1
                and frame.endswith(b"\n")
                and frame.count(b"\n") == 1
            ):
                return bytes(frame[:-1])
            raise ValueError("Unexpected response bytes before task dispatch")
    raise ValueError(
        "The restored process exceeded the checkpoint frame budget"
    )
