"""Exercise current-state uncertainty without changing captured versions."""

import uuid
from typing import Any

from transport.http import (
    INGEST_TOKEN,
    READ_TOKEN,
    WireObject,
    captured_version,
    request,
)

NO_BASELINE = {"status": "unknown", "reason": "no_verified_baseline"}
UNORDERED = {"status": "unknown", "reason": "unordered_writes"}


def mutation(native_id: str, text: str) -> WireObject:
    """Build a write with confirmed content and no trusted native order."""
    return {
        "event_id": str(uuid.uuid4()),
        "operation_id": str(uuid.uuid4()),
        "session_id": "question-session",
        "payload": {
            "kind": "mutation",
            "change": "write",
            "native_id": native_id,
            "text": text,
        },
    }


def append(*events: WireObject, status: int = 200) -> Any:
    """Record writes through the usual Journal authorization."""
    return request("events", status, events=list(events), token=INGEST_TOKEN)


def head(
    version_id: str, status: int = 200, token: str | None = READ_TOKEN
) -> Any:
    """Read current-state evidence through an exact historical version."""
    return request(f"memory-versions/{version_id}/head", status, token=token)


def versions_are_immutable(*events: WireObject) -> None:
    """Check that each exact version still resolves with its full capture."""
    for event in events:
        version_id = captured_version(event["event_id"])
        version = request(f"memory-versions/{version_id}", token=READ_TOKEN)
        assert version["version_id"] == version_id
        assert version["captured_by"] == event["event_id"]
        assert version_id != version["captured_by"]
        assert version["native_id"] == event["payload"]["native_id"]
        assert version["text"] == event["payload"]["text"]


def current_state_smoke() -> None:
    """Cover source-local identities, arrival orders, retries, and old history."""
    missing = str(uuid.uuid4())
    head(missing, 404)
    head(missing, 401, token=None)

    old = mutation("long-history", "Original west")
    append(old)
    old_id = captured_version(old["event_id"])
    for offset in range(0, 104, 26):
        append(
            *(
                mutation("long-history", f"Written region {offset + i}")
                for i in range(26)
            )
        )
    assert head(old_id) == UNORDERED
    recent = request("events?limit=100", token=READ_TOKEN)["events"]
    assert old_id not in {item.get("observed_version_id") for item in recent}
    versions_are_immutable(old)

    unrelated = mutation("unrelated", "east")
    original_receipt = append(unrelated)
    unrelated_id = captured_version(unrelated["event_id"])
    assert head(unrelated_id) == NO_BASELINE
    assert append(unrelated) == original_receipt
    assert captured_version(unrelated["event_id"]) == unrelated_id
    mismatch = mutation("unrelated", "Different")
    mismatch["event_id"] = unrelated["event_id"]
    append(mismatch, status=409)
    assert head(unrelated_id) == NO_BASELINE
    versions_are_immutable(unrelated)
    head(unrelated_id, 401, token=INGEST_TOKEN)

    for regions in (("east", "west"), ("west", "east"), ("west", "west")):
        first, second = (
            mutation("-then-".join(regions), region) for region in regions
        )
        append(first)
        first_id = captured_version(first["event_id"])
        assert head(first_id) == NO_BASELINE
        append(second)
        second_id = captured_version(second["event_id"])
        assert first_id != second_id
        assert head(first_id) == head(second_id) == UNORDERED
        versions_are_immutable(first, second)
        assert head(unrelated_id) == NO_BASELINE

    print(
        "Observed head passed: opposite write arrivals, same text, retries, conflicts, authorization, and long history."
    )


if __name__ == "__main__":
    current_state_smoke()
