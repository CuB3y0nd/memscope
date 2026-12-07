"""Regression checks for capture when delivery slows down or fails."""

import json
import threading
import unittest
from pathlib import Path
from typing import TypedDict
from unittest.mock import patch
from uuid import UUID

from memscope import Collector
from pydantic import TypeAdapter

FIXTURES = Path(__file__).resolve().parents[3] / "tests/contracts"


class _FixtureEvent(TypedDict):
    event_id: str
    session_id: str | None
    payload: dict[str, object]


class _FixtureBatch(TypedDict):
    events: list[_FixtureEvent]
    schema_version: int


class CollectorTests(unittest.TestCase):
    """Exercise the actual producer queue and wire encoding."""

    def test_rejects_unbounded_queue(self) -> None:
        """Reject a capacity that would create an unbounded queue."""
        with self.assertRaises(ValueError):
            Collector(lambda _: True, capacity=0)

    def test_write_retains_known_time_when_other_time_is_unavailable(self) -> None:
        """Preserve valid source time and keep the write when a field is invalid."""
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        collector = Collector(send)
        try:
            event_id = collector.record_write(
                "native-record",
                "Observed text",
                session_id="session",
                created_at="2026-03-09T19:00:00.123456+00:00",
                updated_at="2026-02-30T00:00:00Z",
            )
        finally:
            self.assertTrue(collector.close())

        [batch] = batches
        [event] = json.loads(batch)["events"]
        self.assertEqual(event["event_id"], event_id)
        self.assertEqual(
            event["payload"],
            {
                "kind": "mutation",
                "native_id": "native-record",
                "text": "Observed text",
                "native_times": {"created_at": "2026-03-09T19:00:00.123456+00:00"},
            },
        )

    def test_frozen_retry_and_gap_from_full_queue(self) -> None:
        """Verify immutable retries, a full queue, and explicit capture loss."""
        entered = threading.Event()
        release = threading.Event()
        attempts: list[bytes] = []

        def send(body: bytes) -> bool:
            attempts.append(body)
            if len(attempts) == 1:
                entered.set()
                if not release.wait(2):
                    return False
                raise RuntimeError("exporter failed after delivery")
            return True

        collector = Collector(send, capacity=1)
        try:
            payload: dict[str, object] = {
                "kind": "mutation",
                "native_id": "subscription",
                "text": "Basic",
            }
            first = collector.offer(payload, "first-session")
            self.assertTrue(entered.wait(2))
            payload["text"] = "Pro"
            second = collector.offer(payload, "next-session")
            self.assertIsNotNone(second)
            self.assertIsNone(collector.offer(payload, "next-session"))
        finally:
            release.set()
            drained = collector.close()

        self.assertTrue(drained)
        self.assertEqual(attempts[0], attempts[1])
        captured = [json.loads(item)["events"][0] for item in attempts[1:]]
        self.assertEqual(
            [event["event_id"] for event in captured if event["session_id"]],
            [first, second],
        )
        self.assertEqual(captured[0]["payload"]["text"], "Basic")
        gaps = [event["payload"] for event in captured if event["session_id"] is None]
        self.assertEqual(gaps, [{"kind": "capture_gap", "dropped": 1}])

    def test_wire_contract(self) -> None:
        """Check both observation schema fixtures against collector encoding."""
        for name in ("observations.json", "run-observations.json"):
            with self.subTest(fixture=name):
                self.check_fixture(
                    TypeAdapter(_FixtureBatch).validate_json(
                        (FIXTURES / name).read_bytes()
                    )
                )

    def check_fixture(self, fixture: _FixtureBatch) -> None:
        """Compare producer envelopes with a fixture consumed by Rust."""
        expected = fixture["events"]
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        collector = Collector(send)
        try:
            with patch(
                "memscope.collector.uuid.uuid4",
                side_effect=[UUID(item["event_id"]) for item in expected],
            ):
                for event in expected:
                    self.assertEqual(
                        collector.offer(
                            event["payload"],
                            event["session_id"],
                        ),
                        event["event_id"],
                    )
        finally:
            drained = collector.close()

        self.assertTrue(drained)
        recorded = [json.loads(batch) for batch in batches]
        self.assertEqual(
            recorded,
            [
                {"schema_version": fixture["schema_version"], "events": [event]}
                for event in expected
            ],
        )
