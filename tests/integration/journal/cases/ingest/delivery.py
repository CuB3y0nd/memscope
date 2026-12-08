"""Verify that retransmitted observations and exhausted delivery differ."""

import json
from typing import Any

from memscope import Collector, http_delivery
from transport.http import (
    BASE_URL,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    request,
)
from transport.relay import Fault, delivery_relay

SESSION = "continued-delivery"


def choose_fault(event: dict[str, Any], attempt: int) -> Fault:
    """Lose a recorded acknowledgement and exhaust retries for a distinct write."""
    native_id = event["payload"].get("native_id")
    if native_id == "exhausted-delivery":
        return "unavailable"
    if native_id == "recovered-delivery":
        return ("unavailable", "lose_acknowledgement", "forward")[
            min(attempt, 3) - 1
        ]
    return "forward"


def smoke() -> None:
    """Verify deduplication and a later capture gap against the actual Journal."""
    with delivery_relay(BASE_URL, choose_fault) as (url, attempts):
        collector = Collector(http_delivery(url, INGEST_TOKEN))
        try:
            recovered = collector.record_write(
                "recovered-delivery", "Observed text", session_id=SESSION
            )
            exhausted = collector.record_write(
                "exhausted-delivery", "Undelivered text", session_id=SESSION
            )
            subsequent = collector.record_write(
                "subsequent-delivery", "Still observed", session_id=SESSION
            )
            assert recovered and exhausted and subsequent
        finally:
            delivered = collector.close()
        assert not delivered

    first, committed, retried = attempts[recovered]
    assert first.body == committed.body == retried.body
    assert first.receipts is None
    assert committed.receipts and json.loads(committed.receipts) == json.loads(
        retried.receipts or b"null"
    )
    assert len(attempts[exhausted]) == 3
    assert all(attempt.receipts is None for attempt in attempts[exhausted])
    [gap] = (
        events[0]
        for event_id, events in attempts.items()
        if event_id not in (recovered, exhausted, subsequent)
    )
    [observation] = json.loads(gap.body)["events"]
    assert observation["payload"] == {"kind": "capture_gap", "dropped": 1}
    assert observation["session_id"] == SESSION
    assert gap.receipts

    stored = request(f"events/{SOURCE_ID}/{recovered}", token=READ_TOKEN)
    assert stored["observation"]["payload"]["text"] == "Observed text"
    assert stored["position"] == json.loads(committed.receipts)[0]["position"]
    stored_gap = request(
        f"events/{SOURCE_ID}/{observation['event_id']}", token=READ_TOKEN
    )
    assert stored_gap["observation"] == observation
    later = request(f"events/{SOURCE_ID}/{subsequent}", token=READ_TOKEN)
    assert later["observation"]["payload"]["text"] == "Still observed"
    assert int(later["position"]) > int(stored_gap["position"])
    request(f"events/{SOURCE_ID}/{exhausted}", 404, token=READ_TOKEN)
    print(
        "Delivery passed: identical retries, one committed event, and an explicit capture gap."
    )


if __name__ == "__main__":
    smoke()
