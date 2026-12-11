"""Verify ordered capture and recorded task evidence."""

import json
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import cast

from memscope import Collector, RecallHit, TaskAuthentication, TaskCapture


class ObservationTests(unittest.TestCase):
    """Exercise observation capture and its input bounds."""

    def test_task_start_omits_oversized_utf8_input_in_full(self) -> None:
        """Keep complete bounded input distinct from omitted or unavailable text."""
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        collector = Collector(send)
        try:
            for value in ("é" * 2048, "é" * 2049, None, "\0", ""):
                task = TaskCapture(collector, "session")
                self.assertIsNotNone(task.record_start(value))
        finally:
            self.assertTrue(collector.close())
        evidence = [
            json.loads(body)["events"][0]["payload"]["input"]
            for body in batches
        ]
        self.assertEqual(
            evidence,
            [
                {"status": "available", "text": "é" * 2048},
                {"status": "not_captured"},
                {"status": "not_captured"},
                {"status": "unavailable"},
                {"status": "available", "text": ""},
            ],
        )

    def test_task_start_captures_only_bounded_authentication_evidence(
        self,
    ) -> None:
        """Match the shared envelope and keep the start if identity is absent."""
        fixture = (
            Path(__file__).resolve().parents[4]
            / "tests/contracts/task-authentication-observations.json"
        )
        [expected] = json.loads(fixture.read_text(encoding="utf-8"))["events"]
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        collector = Collector(send)
        try:
            for subject in ("fixture-user", "é" * 65, "user\u0085test"):
                caller = TaskAuthentication(
                    "local-entry", subject, "unix_peer_credentials"
                )
                TaskCapture(collector, "session").record_start(
                    "Question", authentication=caller
                )
        finally:
            self.assertTrue(collector.close())
        events = [json.loads(body)["events"][0] for body in batches]
        self.assertEqual(
            [event.get("authentication") for event in events],
            [expected["authentication"], None, None],
        )
        self.assertTrue(
            all(event["payload"]["kind"] == "task_started" for event in events)
        )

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
            self.assertIsNotNone(
                collector.record_recall("query", (late, early, late))
            )
            self.assertIsNone(
                collector.record_recall(
                    "query", cast(list[RecallHit], native_stream())
                )
            )
        finally:
            self.assertTrue(collector.close())

        payloads = [
            json.loads(body)["events"][0]["payload"] for body in batches
        ]
        retrieval = next(row for row in payloads if row["kind"] == "retrieval")
        self.assertEqual(retrieval["hits"], [late, early, late])
        self.assertIn({"kind": "capture_gap", "dropped": 1}, payloads)

    def test_recall_records_an_empty_result_and_enforces_contract_bounds(
        self,
    ) -> None:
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
                    "query",
                    [hit],
                    run_id="827871d8-0b24-4186-91a5-ade3266fa172",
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

        payloads = [
            json.loads(body)["events"][0]["payload"] for body in batches
        ]
        recalls = [
            row["hits"] for row in payloads if row["kind"] == "retrieval"
        ]
        gaps = sum(
            row["dropped"] for row in payloads if row["kind"] == "capture_gap"
        )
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
            self.assertIsNotNone(
                capture.record_context("actual submitted fragment")
            )
            self.assertIsNotNone(
                capture.record_result(
                    "completed", model="model", output={"answer": "observed"}
                )
            )
        finally:
            self.assertTrue(collector.close())

        context, output = [json.loads(body)["events"][0] for body in batches]
        self.assertEqual(context["session_id"], output["session_id"])
        self.assertEqual(context["run_id"], output["run_id"])
        self.assertEqual(output["payload"]["outcome"], "completed")
        self.assertEqual(
            context["payload"]["fragment"], "actual submitted fragment"
        )
        self.assertIsNone(context["payload"]["retrieval"])

    def test_task_capture_keeps_boundaries_when_optional_content_is_invalid(
        self,
    ) -> None:
        """Retain request and result evidence despite omitted optional content."""
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        collector = Collector(send)
        try:
            capture = TaskCapture(collector, "session")
            self.assertIsNotNone(capture.record_context(""))
            self.assertIsNotNone(
                capture.record_result(
                    "completed",
                    model="m" * 129,
                    output={"answer": float("nan")},
                )
            )
        finally:
            self.assertTrue(collector.close())

        events = [json.loads(body)["events"][0] for body in batches]
        payloads = {
            event["payload"]["kind"]: event["payload"] for event in events
        }
        self.assertIsNone(payloads["context_use"]["fragment"])
        self.assertTrue(
            all(
                item["run_id"] == capture.run_id
                for item in events
                if item["payload"]["kind"] != "capture_gap"
            )
        )
        self.assertEqual(
            payloads["task_result"],
            {
                "kind": "task_result",
                "outcome": "completed",
                "model": None,
                "output": None,
            },
        )
        self.assertEqual(
            sum(
                event["payload"]["dropped"]
                for event in events
                if event["payload"]["kind"] == "capture_gap"
                and event["session_id"] == "session"
            ),
            2,
        )

    def test_write_retains_known_time_when_other_time_is_unavailable(
        self,
    ) -> None:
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
                "native_times": {
                    "created_at": "2026-03-09T19:00:00.123456+00:00"
                },
            },
        )
