"""Verify that retransmitted observations and exhausted delivery differ."""

import json
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from memscope.capture.collector import Collector
from memscope.capture.memory import record_write
from memscope.delivery import http_delivery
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
            recovered = record_write(
                collector,
                "recovered-delivery",
                "Observed text",
                operation_id=str(uuid4()),
                session_id=SESSION,
            )
            exhausted = record_write(
                collector,
                "exhausted-delivery",
                "Undelivered text",
                operation_id=str(uuid4()),
                session_id=SESSION,
            )
            subsequent = record_write(
                collector,
                "subsequent-delivery",
                "Still observed",
                operation_id=str(uuid4()),
                session_id=SESSION,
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
    [report] = json.loads(gap.body)["gaps"]
    [failed] = json.loads(attempts[exhausted][0].body)["events"]
    assert report["reason"] == "acknowledgement_unconfirmed"
    assert report["session_id"] == SESSION
    assert (
        report["first_sequence"]
        == report["last_sequence"]
        == failed["sequence"]
    )
    assert gap.receipts and json.loads(gap.receipts) == []

    stored = request(f"events/{SOURCE_ID}/{recovered}", token=READ_TOKEN)
    assert stored["observation"]["payload"]["text"] == "Observed text"
    assert stored["position"] == json.loads(committed.receipts)[0]["position"]
    scope = urlencode(
        {
            field: report[field]
            for field in (
                "producer_id",
                "producer_epoch",
                "first_sequence",
                "last_sequence",
            )
        }
    )
    coverage = request(
        f"sources/{SOURCE_ID}/coverage?{scope}", token=READ_TOKEN
    )
    assert coverage["status"] == "unknown"
    assert [entry["report"] for entry in coverage["gaps"]] == [report]
    later = request(f"events/{SOURCE_ID}/{subsequent}", token=READ_TOKEN)
    assert later["observation"]["payload"]["text"] == "Still observed"
    assert int(later["observation"]["sequence"]) > int(report["last_sequence"])
    request(f"events/{SOURCE_ID}/{exhausted}", 404, token=READ_TOKEN)
    print(
        "Delivery passed: identical retries, one committed event, and an unconfirmed slot."
    )


if __name__ == "__main__":
    smoke()
