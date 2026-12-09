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
                "native_id": "note",
                "text": "Earlier text",
            }
            first = collector.offer(payload, "first-session")
            self.assertTrue(entered.wait(2))
            payload["text"] = "Later text"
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
            [
                event["event_id"]
                for event in captured
                if event["payload"]["kind"] == "mutation"
            ],
            [first, second],
        )
        self.assertEqual(captured[0]["payload"]["text"], "Earlier text")
        gaps = [
            (event["session_id"], event["payload"]["dropped"])
            for event in captured
            if event["payload"]["kind"] == "capture_gap"
        ]
        self.assertEqual(gaps, [("next-session", 1)])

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

    def test_gap_overflow_keeps_count_without_guessing_the_session(
        self,
    ) -> None:
        """Drain tracked scopes and a bounded source-level overflow count."""
        entered = threading.Event()
        release = threading.Event()
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            if len(batches) == 1:
                entered.set()
                return release.wait(2)
            return True

        collector = Collector(send, capacity=1)
        try:
            self.assertTrue(collector.record_write("note", "Observed text"))
            self.assertTrue(entered.wait(2))
            collector.record_gap()
            collector.record_gap(session_id="tracked")
            collector.record_gap(session_id="tracked")
            collector.record_gap(session_id="overflow")
            collector.record_gap(session_id="invalid\0session")
        finally:
            release.set()
            drained = collector.close()

        self.assertTrue(drained)
        events = [json.loads(batch)["events"][0] for batch in batches[1:]]
        self.assertTrue(
            all(event["payload"]["kind"] == "capture_gap" for event in events)
        )
        self.assertCountEqual(
            [
                (event["session_id"], event["payload"]["dropped"])
                for event in events
            ],
            [(None, 3), ("tracked", 2)],
        )

    def test_new_loss_is_reported_after_retrying_the_original_gap(self) -> None:
        """Keep the in-flight gap immutable and retain losses added later."""
        entered = threading.Event()
        release = threading.Event()
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            if len(batches) == 1:
                entered.set()
                release.wait(2)
                return False
            return True

        collector = Collector(send)
        try:
            collector.record_gap(session_id="continued")
            self.assertTrue(entered.wait(2))
            collector.record_gap(session_id="continued")
        finally:
            release.set()
            drained = collector.close()

        self.assertTrue(drained)
        first, retry, later = batches
        self.assertEqual(first, retry)
        self.assertNotEqual(first, later)
        for batch in (first, later):
            [event] = json.loads(batch)["events"]
            self.assertEqual(event["session_id"], "continued")
            self.assertEqual(
                event["payload"], {"kind": "capture_gap", "dropped": 1}
            )
