"""Verify ordered capture and recorded task evidence."""

import json
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import cast
from uuid import uuid4

from memscope.capture.collector import Collector
from memscope.capture.evidence.authentication import TaskAuthentication
from memscope.capture.evidence.types import RecallHit
from memscope.capture.memory import record_recall, record_write
from memscope.capture.task import TaskEvidence
from memscope.configuration import ExecutionSource, Source

_EXECUTION = ExecutionSource(Source("execution", ""), True, True, True)


class ObservationTests(unittest.TestCase):
    """Exercise observation capture and its input bounds."""

    def test_sessionless_gaps_preserve_each_run(self) -> None:
        """Adjacent missing observations from different tasks stay separate."""
        packets: list[bytes] = []

        def send(body: bytes) -> bool:
            packets.append(body)
            return True

        collector = Collector(send)
        runs = [str(uuid4()), str(uuid4())]
        for run in runs:
            collector.record_gap(run_id=run)
        self.assertTrue(collector.close())
        gaps = [
            g for packet in packets for g in json.loads(packet).get("gaps", [])
        ]
        self.assertEqual([gap.get("run_id") for gap in gaps], runs)

    def test_task_start_marks_oversized_utf8_input_partial(self) -> None:
        """Keep complete bounded input distinct from omitted or unavailable text."""
        batches: list[bytes] = []

        def send(body: bytes) -> bool:
            batches.append(body)
            return True

        collector = Collector(send)
        try:
            for value in ("é" * 2048, "é" * 2049, None, "\0", ""):
                task = TaskEvidence(collector, _EXECUTION, "session")
                self.assertIsNotNone(task.start(value, None, None))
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
                {"status": "truncated", "text": "é" * 2048},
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
                TaskEvidence(collector, _EXECUTION, "session").start(
                    "Question", caller, None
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
            "native_revision": None,
        }
        early: RecallHit = {
            "native_id": "first",
            "text": "Returned second",
            "native_revision": None,
        }
        collector = Collector(send)
        try:
            self.assertIsNotNone(
                record_recall(
                    collector,
                    "query",
                    (late, early, late),
                    operation_id=str(uuid4()),
                )
            )
            self.assertIsNone(
                record_recall(
                    collector,
                    "query",
                    cast(list[RecallHit], native_stream()),
                    operation_id=str(uuid4()),
                )
            )
        finally:
            self.assertTrue(collector.close())

        [retrieval] = [
            event["payload"]
            for body in batches
            for event in json.loads(body)["events"]
        ]
        self.assertEqual(retrieval["hits"], [late, early, late])
        [gap] = [
            gap for body in batches for gap in json.loads(body).get("gaps", [])
        ]
        self.assertEqual(gap["reason"], "capture_failed")
        self.assertEqual(gap["first_sequence"], "1")
        self.assertEqual(gap["last_sequence"], "1")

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
            "native_revision": {
                "native_scope": "controlled",
                "scope_lifecycle": "827871d8-0b24-4186-91a5-ade3266fa172",
                "position": "18446744073709551615",
            },
        }
        collector = Collector(send)
        try:
            self.assertIsNotNone(
                record_recall(collector, "query", [], operation_id=str(uuid4()))
            )
            self.assertIsNotNone(
                record_recall(
                    collector, "query", [hit] * 20, operation_id=str(uuid4())
                )
            )
            self.assertIsNone(
                record_recall(
                    collector, "query", [hit] * 21, operation_id=str(uuid4())
                )
            )
            self.assertIsNotNone(
                record_recall(
                    collector,
                    "query",
                    [hit],
                    operation_id=str(uuid4()),
                    run_id="827871d8-0b24-4186-91a5-ade3266fa172",
                )
            )
            self.assertIsNone(
                record_recall(
                    collector, "é" * 2049, [hit], operation_id=str(uuid4())
                )
            )
            self.assertIsNone(
                record_recall(
                    collector,
                    "query",
                    [
                        {
                            **hit,
                            "native_revision": {
                                "native_scope": "controlled",
                                "scope_lifecycle": "827871d8-0b24-4186-91a5-ade3266fa172",
                                "position": "01",
                            },
                        }
                    ],
                    operation_id=str(uuid4()),
                )
            )
            self.assertIsNone(
                record_recall(
                    collector, "query", [hit], operation_id="invalid-id"
                )
            )
        finally:
            self.assertTrue(collector.close())

        recalls = [
            event["payload"]["hits"]
            for body in batches
            for event in json.loads(body)["events"]
        ]
        missing = {
            sequence
            for body in batches
            for gap in json.loads(body).get("gaps", [])
            for sequence in range(
                int(gap["first_sequence"]), int(gap["last_sequence"]) + 1
            )
        }
        self.assertEqual(recalls, [[], [hit] * 20, [hit]])
        self.assertEqual(missing, {2, 4, 5, 6})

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
            capture = TaskEvidence(collector, _EXECUTION, "session")
            self.assertIsNotNone(
                capture.context("model", "actual submitted fragment", None, [])
            )
            self.assertIsNotNone(
                capture.result("completed", {"answer": "observed"})
            )
        finally:
            self.assertTrue(collector.close())

        context, output = [json.loads(body)["events"][0] for body in batches]
        self.assertEqual(context["session_id"], output["session_id"])
        self.assertEqual(context["run_id"], output["run_id"])
        self.assertEqual(output["payload"]["outcome"], "completed")
        self.assertEqual(
            context["payload"]["request"],
            {"status": "available", "text": "actual submitted fragment"},
        )
        self.assertEqual(context["payload"]["memories"], [])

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
            capture = TaskEvidence(collector, _EXECUTION, "session")
            self.assertIsNotNone(capture.context(None, "", None, []))
            self.assertIsNotNone(capture.context(None, "\ud800", None, []))
            self.assertIsNotNone(
                capture.result("completed", {"answer": float("nan")})
            )
        finally:
            self.assertTrue(collector.close())

        events = [
            event for body in batches for event in json.loads(body)["events"]
        ]
        payloads = {
            event["payload"]["kind"]: event["payload"] for event in events
        }
        self.assertEqual(
            payloads["context_use"]["request"], {"status": "unavailable"}
        )
        self.assertTrue(
            all(item["run_id"] == capture.run_id for item in events)
        )
        self.assertEqual(
            payloads["task_result"],
            {
                "kind": "task_result",
                "outcome": "completed",
                "output": None,
            },
        )
        self.assertTrue(any(json.loads(body).get("gaps") for body in batches))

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
            event_id = record_write(
                collector,
                "native-record",
                "Observed text",
                operation_id=str(uuid4()),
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
                "change": "write",
                "native_id": "native-record",
                "text": "Observed text",
                "native_times": {
                    "created_at": "2026-03-09T19:00:00.123456+00:00"
                },
            },
        )
