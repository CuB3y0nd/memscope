"""Verify the bounded background queue and retry window."""

import json
import threading
import time
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from memscope.capture.collector import Collector
from memscope.capture.memory import record_recall, record_write


class DeliveryTests(unittest.TestCase):
    """Exercise queue pressure and asynchronous delivery failures."""

    def test_rejects_unbounded_queue(self) -> None:
        """Reject a capacity that would create an unbounded queue."""
        with self.assertRaises(ValueError):
            Collector(lambda _: True, capacity=0)

    def test_collector_inherited_into_a_child_cannot_admit_observations(
        self,
    ) -> None:
        """Refuse to write into a queue whose delivery thread stayed in its parent."""
        collector = Collector(lambda _: True)
        try:
            with patch("memscope.capture.collector.getpid", return_value=-1):
                self.assertIsNone(
                    record_write(
                        collector,
                        "note",
                        "child write",
                        operation_id=str(uuid4()),
                    )
                )
                collector.record_gap()
                self.assertFalse(collector.close(timeout=0))
                self.assertIsNone(collector.finish(timeout=0))
            self.assertIsNotNone(
                record_write(
                    collector, "note", "parent write", operation_id=str(uuid4())
                )
            )
        finally:
            self.assertTrue(collector.close())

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
                "change": "write",
                "native_id": "note",
                "text": "Earlier text",
            }
            first = collector.offer(
                payload, "first-session", operation_id=str(uuid4())
            )
            self.assertTrue(entered.wait(2))
            payload["text"] = "Later text"
            second = collector.offer(
                payload, "next-session", operation_id=str(uuid4())
            )
            self.assertIsNotNone(second)
            self.assertIsNone(
                collector.offer(
                    payload, "next-session", operation_id=str(uuid4())
                )
            )
        finally:
            release.set()
            drained = collector.close()

        self.assertTrue(drained)
        self.assertEqual(attempts[0], attempts[1])
        captured = [
            event
            for item in attempts[1:]
            for event in json.loads(item)["events"]
        ]
        self.assertEqual(
            [event["event_id"] for event in captured], [first, second]
        )
        self.assertEqual(captured[0]["payload"]["text"], "Earlier text")
        self.assertEqual([event["sequence"] for event in captured], ["0", "1"])
        producer = captured[0]["producer_id"]
        epoch = captured[0]["producer_epoch"]
        self.assertEqual(UUID(producer).version, 4)
        self.assertEqual(UUID(epoch).version, 4)
        self.assertEqual(captured[1]["producer_id"], producer)
        self.assertEqual(captured[1]["producer_epoch"], epoch)
        gaps = [
            gap for item in attempts for gap in json.loads(item).get("gaps", [])
        ]
        [gap] = gaps
        self.assertEqual(UUID(gap.pop("gap_id")).version, 4)
        self.assertEqual(
            gap,
            {
                "producer_id": producer,
                "producer_epoch": epoch,
                "first_sequence": "2",
                "last_sequence": "2",
                "reason": "queue_full",
                "session_id": "next-session",
            },
        )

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
                record_write(
                    collector,
                    "note",
                    "Observed text",
                    operation_id=str(uuid4()),
                )
            )
            self.assertTrue(entered.wait(2))
            self.assertFalse(collector.close(timeout=0))
        finally:
            release.set()
            drained = collector.close()

        self.assertTrue(drained)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1])

    def test_gap_overflow_reports_only_retained_ranges(self) -> None:
        """Merge adjacent losses in one scope and expose overflow at close."""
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
            self.assertTrue(
                record_write(
                    collector,
                    "note",
                    "Observed text",
                    operation_id=str(uuid4()),
                )
            )
            self.assertTrue(entered.wait(2))
            collector.record_gap(session_id="tracked")
            collector.record_gap(session_id="tracked")
            collector.record_gap(session_id="overflow")
            collector.record_gap(session_id="invalid\0session")
        finally:
            release.set()
            completion = collector.finish()

        assert completion is not None
        self.assertEqual(completion.delivery, "incomplete")
        self.assertEqual(completion.last_allocated_sequence, "4")
        self.assertEqual(completion.known_lost, 4)
        [batch] = [json.loads(batch) for batch in batches[1:]]
        self.assertEqual(batch["events"], [])
        [gap] = batch["gaps"]
        self.assertEqual(gap["session_id"], "tracked")
        self.assertEqual(gap["reason"], "capture_failed")
        self.assertEqual(gap["first_sequence"], "1")
        self.assertEqual(gap["last_sequence"], "2")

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
        gaps = []
        for sequence, body in enumerate((first, later)):
            batch = json.loads(body)
            self.assertEqual(batch["events"], [])
            [gap] = batch["gaps"]
            self.assertEqual(gap["session_id"], "continued")
            self.assertEqual(gap["reason"], "capture_failed")
            self.assertEqual(gap["first_sequence"], str(sequence))
            self.assertEqual(gap["last_sequence"], str(sequence))
            gaps.append(gap)
        self.assertNotEqual(gaps[0]["gap_id"], gaps[1]["gap_id"])

    def test_exhausted_retries_report_unconfirmed_acknowledgement(self) -> None:
        """Retain the position when a delivered observation may have no ack."""
        attempts: list[bytes] = []

        def send(body: bytes) -> bool:
            attempts.append(body)
            return not json.loads(body)["events"]

        collector = Collector(send)
        operation_id = str(uuid4())
        self.assertIsNotNone(
            record_recall(
                collector,
                "original query",
                [],
                operation_id=operation_id,
                session_id="session",
            )
        )
        completion = collector.finish()
        assert completion is not None
        self.assertEqual(completion.delivery, "incomplete")
        self.assertEqual(completion.last_allocated_sequence, "0")
        self.assertEqual(completion.unconfirmed, 1)
        self.assertEqual(completion.known_lost, 0)
        self.assertEqual(completion.unsettled, 0)

        first, retry, last, gap_body = attempts
        self.assertEqual(first, retry)
        self.assertEqual(first, last)
        [sent] = json.loads(first)["events"]
        self.assertEqual(sent["operation_id"], operation_id)
        self.assertNotEqual(sent["operation_id"], sent["event_id"])
        [gap] = json.loads(gap_body)["gaps"]
        self.assertEqual(gap["reason"], "acknowledgement_unconfirmed")
        self.assertEqual(gap["producer_id"], sent["producer_id"])
        self.assertEqual(gap["producer_epoch"], sent["producer_epoch"])
        self.assertEqual(gap["session_id"], sent["session_id"])
        self.assertEqual(gap["first_sequence"], sent["sequence"])
        self.assertEqual(gap["last_sequence"], sent["sequence"])

    def test_capture_failure_reserves_an_exact_run_position(self) -> None:
        """Keep a scoped loss between the delivered positions that bound it."""
        bodies: list[bytes] = []

        def send(body: bytes) -> bool:
            bodies.append(body)
            return True

        run_id = "827871d8-0b24-4186-91a5-ade3266fa172"
        collector = Collector(send)
        try:
            first = record_recall(
                collector,
                "before",
                [],
                operation_id=str(uuid4()),
                session_id="task",
                run_id=run_id,
            )
            self.assertIsNone(
                collector.offer(
                    {"kind": "mutation", "text": float("nan")},
                    "task",
                    run_id=run_id,
                )
            )
            last = record_recall(
                collector,
                "after",
                [],
                operation_id=str(uuid4()),
                session_id="task",
                run_id=run_id,
            )
        finally:
            self.assertTrue(collector.close())
        recorded = [json.loads(body) for body in bodies]
        self.assertEqual(
            [
                (event["event_id"], event["sequence"])
                for batch in recorded
                for event in batch["events"]
            ],
            [(first, "0"), (last, "2")],
        )
        [gap] = [gap for batch in recorded for gap in batch.get("gaps", [])]
        self.assertEqual(gap["first_sequence"], "1")
        self.assertEqual(gap["last_sequence"], "1")
        self.assertEqual(gap["reason"], "capture_failed")
        self.assertEqual(gap["session_id"], "task")
        self.assertEqual(gap["run_id"], run_id)

    def test_sequence_limit_opens_a_new_epoch(self) -> None:
        """Retain the producer and start a new epoch when sequence is exhausted."""
        bodies: list[bytes] = []

        def send(body: bytes) -> bool:
            bodies.append(body)
            return True

        collector = Collector(send)
        try:
            with patch("memscope.capture.stream._MAX_SEQUENCE", 1):
                for native_id in ("first", "last", "next"):
                    self.assertIsNotNone(
                        record_write(
                            collector,
                            native_id,
                            "text",
                            operation_id=str(uuid4()),
                        )
                    )
        finally:
            completion = collector.finish()
        assert completion is not None
        self.assertEqual(completion.delivery, "drained")
        first, last, next_epoch = [
            json.loads(body)["events"][0] for body in bodies
        ]
        self.assertEqual(
            [event["sequence"] for event in (first, last, next_epoch)],
            ["0", "1", "0"],
        )
        self.assertEqual(first["producer_id"], last["producer_id"])
        self.assertEqual(first["producer_id"], next_epoch["producer_id"])
        self.assertEqual(first["producer_epoch"], last["producer_epoch"])
        self.assertNotEqual(
            first["producer_epoch"], next_epoch["producer_epoch"]
        )
        self.assertTrue(completion.earlier_epochs_omitted)
        self.assertEqual(
            completion.producer_epoch, next_epoch["producer_epoch"]
        )
        self.assertEqual(completion.last_allocated_sequence, "0")
