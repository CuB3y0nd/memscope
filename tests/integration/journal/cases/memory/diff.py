"""Compare exact MemoryRefs at one fixed Journal boundary through HTTP and MCP."""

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
from transport.mcp import inspect_request, memory_reference, rpc

BEFORE_EVENT = "00000000-0000-4000-8000-0000000000d1"
AFTER_EVENT = "00000000-0000-4000-8000-0000000000d2"
TWIN_EVENT = "00000000-0000-4000-8000-0000000000d3"
LATER_EVENT = "00000000-0000-4000-8000-0000000000d4"
NO_TIMES_EVENT = "00000000-0000-4000-8000-0000000000d5"
NATIVE_ID = "exact-version-diff"
THROUGH_FILE = Path("memory-diff-through")


def write(event_id: str, text: str, updated_at: str) -> WireObject:
    """Create one independent observed version with controlled metadata."""
    event = copy.deepcopy(json.loads(FIXTURE.read_text())["events"][0])
    event["event_id"] = event_id
    event["operation_id"] = str(uuid.uuid4())
    event["payload"]["native_id"] = NATIVE_ID
    event["payload"]["text"] = text
    event["payload"]["native_times"] = {
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": updated_at,
    }
    event["payload"]["native_write"]["position"] = str(
        9007199254740993 + int(event_id[-2:], 16)
    )
    return cast(WireObject, event)


def arguments(
    reference: WireObject,
    against: WireObject,
    through: str,
    maximum_bytes: int = 8192,
) -> WireObject:
    """Build the shared typed comparison operands and explicit cut."""
    return {
        "reference": reference["reference"],
        "against": against["reference"],
        "through": through,
        "maximum_bytes": maximum_bytes,
    }


def compare(
    reference: WireObject,
    against: WireObject,
    through: str,
    maximum_bytes: int = 8192,
    *,
    token: str = READ_TOKEN,
) -> WireObject:
    """Exercise HTTP and prove MCP returns the same Core comparison."""
    body = arguments(reference, against, through, maximum_bytes)
    http = request("memory-versions/diff", token=token, body=body)
    section = {
        "kind": "memory_diff",
        **{k: v for k, v in body.items() if k != "reference"},
    }
    result = rpc(
        "tools/call",
        inspect_request(reference, section),
        token=token,
    )["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == {"kind": "memory_diff", **http}
    return cast(WireObject, http)


def verify() -> None:
    """Verify changed, identical, bounded, fixed-cut, and denied comparisons."""
    before_text = "shared\nold\nend\n"
    after_text = "shared\nnew\nend\n"
    without_times = write(NO_TIMES_EVENT, before_text, "2026-01-03T00:00:00Z")
    del without_times["payload"]["native_times"]
    receipts = submit(
        [
            write(BEFORE_EVENT, before_text, "2026-01-01T00:00:00Z"),
            write(AFTER_EVENT, after_text, "2026-01-02T00:00:00Z"),
            write(TWIN_EVENT, before_text, "2026-01-03T00:00:00Z"),
            without_times,
        ]
    )
    through = receipts[-1]["position"]
    THROUGH_FILE.write_text(through)
    before = memory_reference(
        SOURCE_ID, NATIVE_ID, captured_version(BEFORE_EVENT)
    )
    after = memory_reference(
        SOURCE_ID, NATIVE_ID, captured_version(AFTER_EVENT)
    )
    twin = memory_reference(SOURCE_ID, NATIVE_ID, captured_version(TWIN_EVENT))
    no_times = memory_reference(
        SOURCE_ID, NATIVE_ID, captured_version(NO_TIMES_EVENT)
    )

    compared = compare(before, after, through)
    assert compared["before"] == {
        "reference": before["reference"],
        "captured_by": {"source_id": SOURCE_ID, "event_id": BEFORE_EVENT},
        "body": {"status": "complete", "byte_length": str(len(before_text))},
    }
    assert compared["after"] == {
        "reference": after["reference"],
        "captured_by": {"source_id": SOURCE_ID, "event_id": AFTER_EVENT},
        "body": {"status": "complete", "byte_length": str(len(after_text))},
    }
    assert compared["through"] == through
    assert compared["text"] == {
        "changed": True,
        "segments": [
            {"status": "unchanged", "text": "shared\n"},
            {"status": "removed", "text": "old\n"},
            {"status": "added", "text": "new\n"},
            {"status": "unchanged", "text": "end\n"},
        ],
    }
    assert compared["native_times"] == {
        "created_at": {
            "before": "2026-01-01T00:00:00Z",
            "after": "2026-01-01T00:00:00Z",
            "changed": False,
        },
        "updated_at": {
            "before": "2026-01-01T00:00:00Z",
            "after": "2026-01-02T00:00:00Z",
            "changed": True,
        },
    }

    identical = compare(before, twin, through)
    assert identical["text"]["changed"] is False
    assert identical["text"]["segments"] == [
        {"status": "unchanged", "text": before_text}
    ]
    assert identical["native_times"]["created_at"]["changed"] is False
    assert identical["native_times"]["updated_at"] == {
        "before": "2026-01-01T00:00:00Z",
        "after": "2026-01-03T00:00:00Z",
        "changed": True,
    }
    missing_metadata = compare(before, no_times, through)
    assert missing_metadata["text"]["changed"] is False
    assert missing_metadata["native_times"]["created_at"] == {
        "before": "2026-01-01T00:00:00Z",
        "after": None,
        "changed": None,
    }
    assert missing_metadata["native_times"]["updated_at"] == {
        "before": "2026-01-01T00:00:00Z",
        "after": None,
        "changed": None,
    }
    unavailable_metadata = compare(no_times, no_times, through)
    assert unavailable_metadata["native_times"]["created_at"]["changed"] is None
    assert unavailable_metadata["native_times"]["updated_at"]["changed"] is None

    bounded = compare(before, after, through, 5)
    assert bounded["text"] == {
        "changed": True,
        "segments": [{"status": "unchanged", "text": "share"}],
    }
    assert bounded["before"]["body"]["status"] == "partial"
    assert bounded["after"]["body"]["status"] == "partial"
    for reference, expected in ((before, before_text), (after, after_text)):
        full = rpc(
            "tools/call",
            inspect_request(
                reference, {"kind": "memory_text", "maximum_bytes": 8192}
            ),
        )["result"]["structuredContent"]
        assert full["text"] == expected and full["truncated"] is False

    submit([write(LATER_EVENT, "a newer value", "2026-01-04T00:00:00Z")])
    assert compare(before, after, through) == compared
    request(
        "memory-versions/diff",
        404,
        token=READ_TOKEN,
        body=arguments(before, after, receipts[0]["position"]),
    )
    request(
        "memory-versions/diff",
        400,
        token=READ_TOKEN,
        body=arguments(before, after, str(int(through) + 1000)),
    )
    for maximum_bytes in (0, 8193):
        request(
            "memory-versions/diff",
            400,
            token=READ_TOKEN,
            body=arguments(before, after, through, maximum_bytes),
        )
    over_budget = rpc(
        "tools/call",
        inspect_request(
            before,
            {
                "kind": "memory_diff",
                "against": after["reference"],
                "through": through,
                "maximum_bytes": 8193,
            },
        ),
    )["result"]
    assert over_budget["structuredContent"] == {
        "error": "invalid_evidence_request"
    }

    missing = memory_reference(SOURCE_ID, NATIVE_ID, str(uuid.uuid4()))
    request(
        "memory-versions/diff",
        404,
        token=READ_TOKEN,
        body=arguments(before, missing, through),
    )
    wrong_key = memory_reference(
        SOURCE_ID, "different-native-id", after["reference"]["version_id"]
    )
    denied = rpc(
        "tools/call",
        inspect_request(
            wrong_key,
            {
                "kind": "memory_diff",
                "against": before["reference"],
                "through": through,
                "maximum_bytes": 8192,
            },
        ),
    )["result"]
    assert denied["structuredContent"] == {"error": "not_found"}
    wrong_source = memory_reference(
        "unregistered-source", NATIVE_ID, before["reference"]["version_id"]
    )
    with_generation = copy.deepcopy(before)
    with_generation["reference"]["key"]["generation"] = "1"
    namespaced = copy.deepcopy(before)
    namespaced["reference"]["key"]["native_key"] = {
        "kind": "namespaced",
        "namespace": ["tenant"],
        "key": NATIVE_ID,
    }
    composite = copy.deepcopy(before)
    composite["reference"]["key"]["native_key"] = {
        "kind": "composite",
        "parts": ["tenant", NATIVE_ID],
    }
    for invalid in (wrong_source, with_generation, namespaced, composite):
        request(
            "memory-versions/diff",
            404,
            token=READ_TOKEN,
            body=arguments(invalid, after, through),
        )
    for token in (None, INGEST_TOKEN, EXECUTION_TOKEN, "invalid"):
        status = 401
        request(
            "memory-versions/diff",
            status,
            token=token,
            body=arguments(before, after, through),
        )
        rpc(
            "tools/call",
            inspect_request(
                before,
                {
                    "kind": "memory_diff",
                    "against": after["reference"],
                    "through": through,
                    "maximum_bytes": 8192,
                },
            ),
            token=token,
            status=status,
        )
    print(
        "Version Diff passed: exact refs, fixed cut, metadata, limits, and denial."
    )


def verify_released() -> None:
    """Distinguish unavailable bodies from metadata at the same fixed cut."""
    through = THROUGH_FILE.read_text()
    before = memory_reference(
        SOURCE_ID, NATIVE_ID, captured_version(BEFORE_EVENT)
    )
    after = memory_reference(
        SOURCE_ID, NATIVE_ID, captured_version(AFTER_EVENT)
    )
    compared = compare(before, after, through)
    assert compared["before"]["body"] == {
        "status": "unavailable",
        "byte_length": None,
    }
    assert compared["after"]["body"]["status"] == "complete"
    assert compared["text"] == {"changed": None, "segments": []}
    assert compared["native_times"]["updated_at"]["changed"] is True
    print("Version Diff unavailable-body handling passed.")


if __name__ == "__main__":
    if sys.argv[1:] == ["released"]:
        verify_released()
    else:
        verify()
