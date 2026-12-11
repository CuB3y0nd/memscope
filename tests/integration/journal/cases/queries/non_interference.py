"""Compare Journal inspection and native recall for expiring memory."""

import json
from dataclasses import dataclass

from transport.http import (
    FIXTURE,
    READ_TOKEN,
    SOURCE_ID,
    captured_version,
    request,
)
from transport.mcp import inspect_request, memory_reference, rpc

LIFETIME = 10


@dataclass
class ExpiringMemory:
    """Provide a controlled backend that refreshes expiration on a hit."""

    text: str
    expires_at: int = LIFETIME
    recalls: int = 0

    def recall(self, now: int) -> str | None:
        """Return live memory and extend its lifetime after a successful recall."""
        self.recalls += 1
        if now >= self.expires_at:
            return None
        self.expires_at = now + LIFETIME
        return self.text


def verify_non_interference() -> None:
    """Exercise the same later task after no inspection, Journal reads, or recall."""
    write = json.loads(FIXTURE.read_text(encoding="utf-8"))["events"][0]
    version_id = captured_version(write["event_id"])
    content: str = write["payload"]["text"]
    baseline = ExpiringMemory(content)
    journal_reads = ExpiringMemory(content)
    native_reads = ExpiringMemory(content)

    reference = memory_reference(
        SOURCE_ID, write["payload"]["native_id"], version_id
    )
    call = inspect_request(
        reference,
        {"kind": "memory_text", "maximum_bytes": len(content.encode())},
    )
    for now in (3, 6, 9):
        http = request(f"memory-versions/{version_id}", token=READ_TOKEN)
        mcp = rpc("tools/call", call)["result"]
        assert mcp["isError"] is False
        assert mcp["structuredContent"] == {
            "kind": "memory_text",
            "reference": reference["reference"],
            "text": http["text"],
            "truncated": False,
        }
        assert http["text"] == content
        assert native_reads.recall(now) == content

    assert (baseline.recalls, journal_reads.recalls, native_reads.recalls) == (
        0,
        0,
        3,
    )
    assert (
        baseline.expires_at,
        journal_reads.expires_at,
        native_reads.expires_at,
    ) == (
        LIFETIME,
        LIFETIME,
        9 + LIFETIME,
    )
    task_time = LIFETIME + 1
    assert baseline.recall(task_time) is None
    assert journal_reads.recall(task_time) is None
    assert native_reads.recall(task_time) == content
    print(
        "Observer-effect control passed: only extra native recalls kept memory live."
    )


if __name__ == "__main__":
    verify_non_interference()
