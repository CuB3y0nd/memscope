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


def append(*events: WireObject) -> None:
    """Record writes through the usual Journal authorization."""
    request("events", events=list(events), token=INGEST_TOKEN)


def head(
    version_id: str, status: int = 200, token: str | None = READ_TOKEN
) -> Any:
    """Read current-state evidence through an exact historical version."""
    return request(f"memory-versions/{version_id}/head", status, token=token)


def current_state_smoke() -> None:
    """Read state through authorized historical versions without inferring order."""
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
    historical = request(f"memory-versions/{old_id}", token=READ_TOKEN)
    assert historical["captured_by"] == old["event_id"]
    assert historical["text"] == old["payload"]["text"]

    unrelated = mutation("unrelated", "east")
    append(unrelated)
    unrelated_id = captured_version(unrelated["event_id"])
    head(unrelated_id, 401, token=INGEST_TOKEN)

    for native_id, second_text in (
        ("changed-text", "east"),
        ("same-text", "west"),
    ):
        first = mutation(native_id, "west")
        second = mutation(native_id, second_text)
        append(first)
        first_id = captured_version(first["event_id"])
        append(second)
        second_id = captured_version(second["event_id"])
        assert first_id != second_id
        assert head(first_id) == head(second_id) == UNORDERED

    assert head(unrelated_id) == NO_BASELINE
    print(
        "Observed head passed: unordered writes, isolated identities, authorization, and long history."
    )


if __name__ == "__main__":
    current_state_smoke()
