"""Regression checks for capture when delivery slows down or fails."""

import json
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from collector import Collector

FIXTURES = Path(__file__).resolve().parents[2] / "tests/contracts"


class CollectorTests(unittest.TestCase):
    """Exercise the actual producer queue and wire encoding."""

    def test_frozen_retry_and_gap_from_full_queue(self) -> None:
        entered = threading.Event()
        release = threading.Event()
        attempts: list[bytes] = []

        def send(body: bytes) -> bool:
            attempts.append(body)
            if len(attempts) == 1:
                entered.set()
                if not release.wait(2):
                    return False
                raise OSError("response lost after delivery")
            return True

        collector = Collector(send, capacity=1)
        try:
            payload = {"kind": "mutation", "native_id": "subscription", "text": "Basic"}
            first = collector.offer(payload, "onboarding")
            self.assertTrue(entered.wait(2))
            payload["text"] = "Pro"
            second = collector.offer(payload, "support")
            self.assertIsNotNone(second)
            self.assertIsNone(collector.offer(payload, "support"))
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
        for name in ("observations.json", "run-observations.json"):
            with self.subTest(fixture=name):
                self.check_fixture(json.loads((FIXTURES / name).read_text()))

    def check_fixture(self, fixture) -> None:
        """Compare producer envelopes with a fixture consumed by Rust."""
        expected = fixture["events"]
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        collector = Collector(send)
        try:
            with patch(
                "collector.uuid.uuid4",
                side_effect=[UUID(item["event_id"]) for item in expected],
            ):
                for event in expected:
                    self.assertEqual(
                        collector.offer(
                            event["payload"],
                            event["session_id"],
                            schema_version=fixture["schema_version"],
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
