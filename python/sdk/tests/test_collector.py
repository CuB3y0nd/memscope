"""Regression checks for capture when delivery slows down or fails."""

import json
import threading
import time
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict, cast
from unittest.mock import patch
from uuid import UUID

from memscope import Collector, RecallHit, RecallSlot, TaskCapture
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

    def test_recall_keeps_native_order_and_rejects_lazy_results(self) -> None:
        """Freeze one returned list and avoid consuming an unknown result stream."""
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        def native_stream() -> Iterator[RecallHit]:
            self.fail("capture attempted to consume the native stream")
            yield late

        late: RecallHit = {
            "native_id": "last",
            "text": "Returned first",
            "mutation_event_id": None,
        }
        early: RecallHit = {
            "native_id": "first",
            "text": "Returned second",
            "mutation_event_id": None,
        }
        collector = Collector(send)
        try:
            self.assertIsNotNone(collector.record_recall("query", (late, early, late)))
            self.assertIsNone(
                collector.record_recall("query", cast(list[RecallHit], native_stream()))
            )
        finally:
            self.assertTrue(collector.close())

        payloads = [json.loads(body)["events"][0]["payload"] for body in batches]
        retrieval = next(row for row in payloads if row["kind"] == "retrieval")
        self.assertEqual(retrieval["hits"], [late, early, late])
        self.assertIn({"kind": "capture_gap", "dropped": 1}, payloads)

    def test_recall_records_an_empty_result_and_enforces_contract_bounds(self) -> None:
        """Distinguish a native empty result from invalid captured evidence."""
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        hit: RecallHit = {
            "native_id": "known",
            "text": "Returned memory",
            "mutation_event_id": "827871d8-0b24-4186-91a5-ade3266fa172",
        }
        collector = Collector(send)
        try:
            self.assertIsNotNone(collector.record_recall("query", []))
            self.assertIsNotNone(collector.record_recall("query", [hit] * 20))
            self.assertIsNone(collector.record_recall("query", [hit] * 21))
            self.assertIsNone(
                collector.record_recall(
                    "query", [hit], run_id="827871d8-0b24-4186-91a5-ade3266fa172"
                )
            )
            self.assertIsNone(collector.record_recall("é" * 2049, [hit]))
            self.assertIsNone(
                collector.record_recall(
                    "query", [{**hit, "mutation_event_id": "unverified-id"}]
                )
            )
        finally:
            self.assertTrue(collector.close())

        payloads = [json.loads(body)["events"][0]["payload"] for body in batches]
        recalls = [row["hits"] for row in payloads if row["kind"] == "retrieval"]
        gaps = sum(row["dropped"] for row in payloads if row["kind"] == "capture_gap")
        self.assertEqual(recalls, [[], [hit] * 20])
        self.assertEqual(gaps, 4)

    def test_task_capture_binds_model_evidence_and_preserves_missing_origin(
        self,
    ) -> None:
        """Share one run identity without inferring a recall link from context text."""
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        collector = Collector(send)
        try:
            capture = TaskCapture(collector, "session")
            self.assertIsNotNone(capture.record_context("actual submitted fragment"))
            self.assertIsNotNone(
                capture.record_result(
                    "completed", model="model", output={"answer": "observed"}
                )
            )
        finally:
            self.assertTrue(collector.close())

        context, output = [json.loads(body)["events"][0] for body in batches]
        self.assertEqual(context["session_id"], output["session_id"])
        self.assertEqual(context["payload"]["run_id"], output["payload"]["run_id"])
        self.assertEqual(output["payload"]["outcome"], "completed")
        self.assertEqual(context["payload"]["fragment"], "actual submitted fragment")
        self.assertIsNone(context["payload"]["retrieval"])

    def test_sdk_methods_emit_the_shared_cross_source_reference(self) -> None:
        """Exercise the public capture methods against the Rust wire fixtures."""
        expected_recall = json.loads((FIXTURES / "observations.json").read_text())[
            "events"
        ][1]
        expected_context = json.loads((FIXTURES / "run-observations.json").read_text())[
            "events"
        ][0]
        hits = TypeAdapter(list[RecallHit]).validate_python(
            expected_recall["payload"]["hits"]
        )
        origin = TypeAdapter(RecallSlot).validate_python(
            expected_context["payload"]["retrieval"]
        )
        session = expected_context["session_id"]
        backend_batches: list[bytes] = []
        execution_batches: list[bytes] = []

        def send_backend(body: bytes) -> bool:
            backend_batches.append(body)
            return True

        def send_execution(body: bytes) -> bool:
            execution_batches.append(body)
            return True

        backend = Collector(send_backend)
        execution = Collector(send_execution)
        try:
            event_ids = [
                expected_context["payload"]["run_id"],
                origin["event_id"],
                expected_context["event_id"],
            ]
            with patch(
                "memscope.collector.uuid.uuid4",
                side_effect=[UUID(item) for item in event_ids],
            ):
                task = TaskCapture(execution, session)
                backend.record_recall(
                    expected_recall["payload"]["query"],
                    hits,
                    session_id=session,
                    run_id=task.run_id,
                )
                task.record_context(
                    expected_context["payload"]["fragment"], origin=origin
                )
            task.record_context(
                "retained fragment", origin={**origin, "source_id": "invalid source"}
            )
        finally:
            self.assertTrue(backend.close())
            self.assertTrue(execution.close())

        [recall] = [json.loads(body)["events"][0] for body in backend_batches]
        context, malformed = [
            json.loads(body)["events"][0] for body in execution_batches
        ]
        self.assertEqual(recall, expected_recall)
        self.assertEqual(context, expected_context)
        self.assertEqual(malformed["payload"]["fragment"], "retained fragment")
        self.assertIsNone(malformed["payload"]["retrieval"])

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
            self.assertIsNotNone(collector.record_write("note", "Observed text"))
            self.assertTrue(entered.wait(2))
            self.assertFalse(collector.close(timeout=0))
        finally:
            release.set()
            drained = collector.close()

        self.assertTrue(drained)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1])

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
