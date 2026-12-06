"""Exercise current-state uncertainty without changing captured versions."""

import uuid

from smoke import INGEST_TOKEN, READ_TOKEN, request

NO_BASELINE = {"status": "unknown", "reason": "no_verified_baseline"}
UNORDERED = {"status": "unknown", "reason": "unordered_writes"}


def mutation(native_id, text):
    """Build a write with confirmed content and no trusted native order."""
    return {
        "event_id": str(uuid.uuid4()),
        "session_id": "support",
        "payload": {"kind": "mutation", "native_id": native_id, "text": text},
    }


def append(*events, status=200):
    """Record writes through the usual Journal authorization."""
    return request("events", status, events=list(events), token=INGEST_TOKEN)


def head(event, status=200, token=READ_TOKEN):
    """Read current-state evidence through an exact historical version."""
    return request(f"memory-versions/{event['event_id']}/head", status, token=token)


def versions_are_immutable(*events):
    """Check that each exact version still resolves with its full capture."""
    for event in events:
        version = request(f"memory-versions/{event['event_id']}", token=READ_TOKEN)
        assert version["version_id"] == version["captured_by"] == event["event_id"]
        assert version["native_id"] == event["payload"]["native_id"]
        assert version["text"] == event["payload"]["text"]


def current_state_smoke():
    """Cover source-local identities, arrival orders, retries, and old history."""
    missing = mutation("missing", "Missing")
    head(missing, 404)
    head(missing, 401, token=None)

    old = mutation("long-history", "Original Basic")
    append(old)
    for offset in range(0, 104, 26):
        append(
            *(mutation("long-history", f"Written plan {offset + i}") for i in range(26))
        )
    assert head(old) == UNORDERED
    versions = request("memories", token=READ_TOKEN)
    assert old["event_id"] not in {item["version_id"] for item in versions}
    versions_are_immutable(old)

    unrelated = mutation("unrelated", "Pro")
    original_receipt = append(unrelated)
    assert head(unrelated) == NO_BASELINE
    assert append(unrelated) == original_receipt
    mismatch = mutation("unrelated", "Different")
    mismatch["event_id"] = unrelated["event_id"]
    append(mismatch, status=409)
    assert head(unrelated) == NO_BASELINE
    versions_are_immutable(unrelated)
    head(unrelated, 401, token=INGEST_TOKEN)

    for plans in (("Pro", "Basic"), ("Basic", "Pro"), ("Basic", "Basic")):
        first, second = (mutation("-then-".join(plans), plan) for plan in plans)
        append(first)
        assert head(first) == NO_BASELINE
        append(second)
        assert head(first) == head(second) == UNORDERED
        versions_are_immutable(first, second)
        assert head(unrelated) == NO_BASELINE

    print(
        "Observed head passed: opposite write arrivals, same text, retries, conflicts, authorization, and long history."
    )


if __name__ == "__main__":
    current_state_smoke()
