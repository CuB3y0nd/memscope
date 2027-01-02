"""Exercise authorized observed-version history pages through HTTP and MCP."""

import copy
import json
import sys
import uuid
from pathlib import Path
from typing import cast

from transport.http import (
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    captured_version,
    request,
    submit,
)
from transport.mcp import rpc

CURSOR_FILE = Path("memory-history-cursor")
GENERATION_FILE = Path("memory-history-generation")
NATIVE_ID = "paged-memory-history"


def key(native_id: str = NATIVE_ID, source_id: str = SOURCE_ID) -> WireObject:
    """Build one complete native key accepted by the local Journal."""
    return {
        "source_id": source_id,
        "native_key": {"kind": "id", "id": native_id},
    }


def write(position: int | None, text: str) -> WireObject:
    """Create one independently observed write with optional native ordering."""
    event = copy.deepcopy(json.loads(FIXTURE.read_text())["events"][0])
    event["event_id"] = str(uuid.uuid4())
    event["operation_id"] = str(uuid.uuid4())
    event["payload"]["native_id"] = NATIVE_ID
    event["payload"]["text"] = text
    if position is None:
        del event["payload"]["native_write"]
    else:
        event["payload"]["native_write"]["position"] = str(position)
    return cast(WireObject, event)


def page(
    native_key: WireObject,
    *,
    order: str = "native",
    limit: int | None = None,
    after: str | None = None,
    status: int = 200,
    token: str | None = READ_TOKEN,
) -> WireObject:
    """Require HTTP and MCP to return the same authorized history result."""
    body: WireObject = {"key": native_key, "order": order}
    if limit is not None:
        body["limit"] = limit
    if after is not None:
        body["after"] = after
    http = request(
        "memory-versions/history/page", status, token=token, body=body
    )
    result = rpc(
        "tools/call",
        {"name": "page_memory_history", "arguments": body},
        token=token,
        status=401 if status == 401 else 200,
    )
    if status != 401:
        assert result["result"]["structuredContent"] == http
    return cast(WireObject, http)


def ids(result: WireObject) -> list[str]:
    """Return immutable version IDs in their actual page order."""
    return [row["version_id"] for row in result["versions"]]


def verify() -> None:
    """Check native ordering, fallback, fixed cuts, scope, and terminal pages."""
    first = write(30, "first")
    middle = write(10, "middle")
    fallback = write(None, "without native order")
    fallback_two = write(None, "another receipt fallback")
    other = copy.deepcopy(fallback)
    other["event_id"] = str(uuid.uuid4())
    other["payload"]["native_id"] = "another-paged-record"
    gap_id = str(uuid.uuid4())
    request(
        "events",
        token=INGEST_TOKEN,
        gaps=[
            {
                "gap_id": gap_id,
                "producer_id": str(uuid.uuid4()),
                "producer_epoch": str(uuid.uuid4()),
                "first_sequence": "0",
                "last_sequence": "1",
                "reason": "capture_failed",
            }
        ],
    )
    operation = copy.deepcopy(
        json.loads(
            FIXTURE.with_name("extraction-observations.json").read_text()
        )["events"][0]
    )
    operation["event_id"] = str(uuid.uuid4())
    operation["operation_id"] = first["operation_id"]
    submit([operation, first, middle, fallback, fallback_two, other])
    first_id = captured_version(first["event_id"])
    middle_id = captured_version(middle["event_id"])
    fallback_id = captured_version(fallback["event_id"])
    fallback_two_id = captured_version(fallback_two["event_id"])
    other_id = captured_version(other["event_id"])

    initial = page(key(), limit=1)
    assert ids(initial) == [first_id]
    assert initial["native_order_incomplete"] is True
    assert initial["versions"][0]["order_basis"] == "native"
    assert initial["versions"][0]["captured_by"] == {
        "source_id": SOURCE_ID,
        "event_id": first["event_id"],
    }
    assert initial["operations"] == [
        {
            "version_id": first_id,
            "reference": {
                "source_id": SOURCE_ID,
                "event_id": operation["event_id"],
            },
            "operation_id": operation["operation_id"],
            "name": "extract",
        }
    ]
    assert initial["projection_revision"] == "memory-history-v1"
    assert gap_id in [gap["report"]["gap_id"] for gap in initial["gaps"]]
    assert initial["gaps_truncated"] is False
    continuation = initial["next_cursor"]
    assert continuation
    CURSOR_FILE.write_text(continuation)
    restore_generation = initial["restore_generation"]
    assert restore_generation
    GENERATION_FILE.write_text(restore_generation)

    later = write(20, "later")
    submit([later])
    later_id = captured_version(later["event_id"])
    second = page(key(), after=continuation)
    assert ids(second) == [middle_id]
    third = page(key(), after=second["next_cursor"])
    assert ids(third) == [fallback_two_id]
    fourth = page(key(), after=third["next_cursor"])
    assert ids(fourth) == [fallback_id]
    assert fourth["versions"][0]["order_basis"] == "receipt"
    assert fourth["next_cursor"] is None
    assert fourth["through"] == initial["through"]
    assert fourth["restore_generation"] == restore_generation
    assert fourth["projection_revision"] == initial["projection_revision"]

    refreshed = page(key(), limit=10)
    assert ids(refreshed) == [
        first_id,
        later_id,
        middle_id,
        fallback_two_id,
        fallback_id,
    ]
    assert int(refreshed["through"]) > int(initial["through"])
    receipt = page(key(), order="receipt", limit=10)
    assert ids(receipt) == [
        later_id,
        fallback_two_id,
        fallback_id,
        middle_id,
        first_id,
    ]
    assert receipt["native_order_incomplete"] is False
    assert all(row["order_basis"] == "receipt" for row in receipt["versions"])

    empty = page(key("missing-paged-record"))
    assert empty["versions"] == [] and empty["next_cursor"] is None
    other_page = page(key("another-paged-record"))
    assert ids(other_page) == [other_id]
    for native_key, order in (
        (key("another-paged-record"), "native"),
        (key(), "receipt"),
    ):
        assert page(
            native_key, order=order, after=continuation, status=400
        ) == {"error": "invalid_cursor"}
    tampered = ("A" if continuation[0] != "A" else "B") + continuation[1:]
    for invalid in ("", "invalid+", "A" * 2048, tampered):
        assert (
            page(key(), after=invalid, status=400)["error"] == "invalid_cursor"
        )
    assert page(key(), after=continuation, limit=2, status=400)["error"] == (
        "invalid_cursor"
    )
    for limit in (0, 101):
        assert (
            page(key(), limit=limit, status=400)["error"] == "invalid_page_size"
        )
    for invalid_key in (
        key(NATIVE_ID, "unregistered-source"),
        {**key(), "generation": "1"},
    ):
        assert page(invalid_key, status=404) == {"error": "not_found"}
    for token in (None, INGEST_TOKEN, EXECUTION_TOKEN, "invalid"):
        page(key(), status=401, token=token)
        page(key(), after=continuation, status=401, token=token)
        request(f"memory-versions/{first_id}", 401, token=token)
    assert (
        request(f"memory-versions/{first_id}", token=READ_TOKEN)["text"]
        == "first"
    )

    filler = [write(1000 + index, f"filler {index}") for index in range(100)]
    for start in range(0, len(filler), 25):
        submit(filler[start : start + 25])
    full_first = page(key(), limit=100)
    assert len(full_first["versions"]) == 100
    assert len(set(ids(full_first))) == 100
    remainder = page(key(), after=full_first["next_cursor"])
    assert len(remainder["versions"]) == 5
    assert remainder["through"] == full_first["through"]
    assert remainder["next_cursor"] is None
    print(
        "Memory history passed: 105 versions, fixed cuts, fallback, scope, and authorization."
    )


def verify_stale() -> None:
    """Reject a validly signed continuation beyond the restored Journal cut."""
    restored = page(key())
    assert restored["restore_generation"] != GENERATION_FILE.read_text()
    assert page(key(), after=CURSOR_FILE.read_text(), status=400) == {
        "error": "invalid_cursor"
    }
    print("Memory history stale-cursor handling passed.")


if __name__ == "__main__":
    if sys.argv[1:] == ["stale"]:
        verify_stale()
    else:
        verify()
