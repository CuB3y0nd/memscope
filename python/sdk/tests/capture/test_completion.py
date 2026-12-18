"""Verify the producer evidence returned after a finite workload stops."""

import json
import threading
from uuid import uuid4

from memscope.capture.collector import Collector
from memscope.capture.memory import record_write


def test_finish_identifies_the_final_allocated_position() -> None:
    """Bind a producer report to the exact positions submitted to delivery."""
    bodies: list[bytes] = []

    def send(body: bytes) -> bool:
        bodies.append(body)
        return True

    collector = Collector(send)
    try:
        assert record_write(
            collector, "note", "Observed note", operation_id=str(uuid4())
        )
        collector.record_gap(session_id="session")
        report = collector.finish()
    finally:
        collector.close()

    assert report is not None
    batches = [json.loads(body) for body in bodies]
    [event] = [event for batch in batches for event in batch["events"]]
    [gap] = [gap for batch in batches for gap in batch.get("gaps", [])]
    assert report.producer_id == event["producer_id"] == gap["producer_id"]
    assert (
        report.producer_epoch
        == event["producer_epoch"]
        == gap["producer_epoch"]
    )
    assert report.last_allocated_sequence == gap["last_sequence"] == "1"
    assert report.known_lost == 1
    assert report.unconfirmed == report.unsettled == 0
    assert report.delivery == "drained"


def test_finish_preserves_an_empty_closed_stream() -> None:
    """Distinguish a started collector with zero allocations from no report."""
    collector = Collector(lambda _: True)
    first = collector.finish()
    assert first is not None
    assert first.last_allocated_sequence is None
    assert first.known_lost == first.unconfirmed == first.unsettled == 0
    assert first.delivery == "drained"

    assert (
        record_write(
            collector, "late", "Workload has stopped", operation_id=str(uuid4())
        )
        is None
    )
    collector.record_gap(session_id="late")
    assert collector.finish() == first


def test_finish_reports_unsettled_observations_at_timeout() -> None:
    """Keep a timed-out summary fixed after a later drain obtains a receipt."""
    entered = threading.Event()
    release = threading.Event()

    def send(_: bytes) -> bool:
        entered.set()
        return release.wait(2)

    collector = Collector(send)
    try:
        assert record_write(
            collector, "note", "Observed note", operation_id=str(uuid4())
        )
        assert entered.wait(2)
        timed = collector.finish(timeout=0)
    finally:
        release.set()
        finished = collector.finish()

    assert timed is not None and finished is not None
    assert timed.delivery == "timed_out"
    assert (
        timed.last_allocated_sequence == finished.last_allocated_sequence == "0"
    )
    assert timed.unsettled == 1
    assert timed.known_lost == timed.unconfirmed == 0
    assert finished.delivery == "drained"
    assert finished.unsettled == 0
