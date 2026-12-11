"""Verify SDK events against the shared wire fixtures."""

import json
import unittest
from pathlib import Path
from typing import NotRequired, TypedDict
from unittest.mock import patch
from uuid import UUID

from memscope import Collector, RecallHit, RecallSlot, TaskCapture
from pydantic import TypeAdapter

FIXTURES = Path(__file__).resolve().parents[4] / "tests/contracts"


class _FixtureEvent(TypedDict):
    event_id: str
    session_id: str | None
    run_id: NotRequired[str]
    payload: dict[str, object]


class _FixtureBatch(TypedDict):
    events: list[_FixtureEvent]
    schema_version: int


class ContractTests(unittest.TestCase):
    """Compare the Python producer with shared observation fixtures."""

    def test_sdk_methods_emit_the_shared_cross_source_reference(self) -> None:
        """Exercise the public capture methods against the Rust wire fixtures."""
        expected_recall = json.loads(
            (FIXTURES / "observations.json").read_text()
        )["events"][1]
        expected_context = json.loads(
            (FIXTURES / "run-observations.json").read_text()
        )["events"][0]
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
                expected_context["run_id"],
                origin["event_id"],
                expected_context["payload"]["invocation_id"],
                expected_context["event_id"],
            ]
            with patch(
                "memscope.capture.collector.uuid.uuid4",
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
                "retained fragment",
                origin={**origin, "source_id": "invalid source"},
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
        self.assertEqual(malformed["run_id"], context["run_id"])
        self.assertNotEqual(
            malformed["payload"]["invocation_id"],
            context["payload"]["invocation_id"],
        )
        self.assertEqual(malformed["payload"]["fragment"], "retained fragment")
        self.assertIsNone(malformed["payload"]["retrieval"])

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
                "memscope.capture.collector.uuid.uuid4",
                side_effect=[UUID(item["event_id"]) for item in expected],
            ):
                for event in expected:
                    self.assertEqual(
                        collector.offer(
                            event["payload"],
                            event["session_id"],
                            run_id=event.get("run_id"),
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
