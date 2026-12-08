"""Verify the bounded background queue and retry window."""

import json
import threading
import time
import unittest

from memscope import Collector


class DeliveryTests(unittest.TestCase):
    """Exercise queue pressure and asynchronous delivery failures."""

    def test_rejects_unbounded_queue(self) -> None:
        """Reject a capacity that would create an unbounded queue."""
        with self.assertRaises(ValueError):
            Collector(lambda _: True, capacity=0)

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
        gaps = [
            event["payload"]
            for event in captured
            if event["session_id"] is None
        ]
        self.assertEqual(gaps, [{"kind": "capture_gap", "dropped": 1}])

    def test_close_preserves_the_delivery_retry_window(self) -> None:
        """Give an unavailable exporter time to recover while draining."""
        entered = threading.Event()
        release = threading.Event()
        attempts: list[bytes] = []
        unavailable_until = 0.0

        def send(body: bytes) -> bool:
            nonlocal unavailable_until
            attempts.append(body)
            if len(attempts) == 1:
                entered.set()
                if release.wait(2):
                    unavailable_until = time.monotonic() + 0.2
                return False
            return time.monotonic() >= unavailable_until

        collector = Collector(send)
        try:
            self.assertIsNotNone(
                collector.record_write("note", "Observed text")
            )
            self.assertTrue(entered.wait(2))
            self.assertFalse(collector.close(timeout=0))
        finally:
            release.set()
            drained = collector.close()

        self.assertTrue(drained)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1])
