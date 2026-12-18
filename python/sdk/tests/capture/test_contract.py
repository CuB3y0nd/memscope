"""Verify SDK events against the shared wire fixtures."""

import json
import unittest
from pathlib import Path
from typing import NotRequired, TypedDict
from unittest.mock import patch
from uuid import UUID

from memscope.capture.collector import Collector
from memscope.capture.evidence.types import RecallHit, RecallSlot
from memscope.capture.memory import record_recall
from memscope.capture.task import TaskEvidence
from memscope.configuration import ExecutionSource, Source
from pydantic import TypeAdapter

FIXTURES = Path(__file__).resolve().parents[4] / "tests/contracts"


class _FixtureEvent(TypedDict):
    event_id: str
    producer_id: str
    producer_epoch: str
    session_id: str | None
    run_id: NotRequired[str]
    payload: dict[str, object]


class _FixtureBatch(TypedDict):
    events: list[_FixtureEvent]
    schema_version: int


class ContractTests(unittest.TestCase):
    """Compare the Python producer with shared observation fixtures."""

    def check_stream_position(
        self, event: dict[str, object], sequence: int
    ) -> tuple[str, str]:
        """Verify generated stream fields independently of fixture identities."""
        producer = event["producer_id"]
        epoch = event["producer_epoch"]
        assert isinstance(producer, str)
        assert isinstance(epoch, str)
        self.assertEqual(UUID(producer).version, 4)
        self.assertEqual(UUID(epoch).version, 4)
        self.assertEqual(event["sequence"], str(sequence))
        return producer, epoch

    def with_stream_position(
        self, event: _FixtureEvent, position: tuple[str, str], sequence: int
    ) -> dict[str, object]:
        """Substitute a live position for identities assigned in the fixture."""
        producer, epoch = position
        return {
            **event,
            "producer_id": producer,
            "producer_epoch": epoch,
            "sequence": str(sequence),
        }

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
            expected_context["payload"]["memories"][0]["sources"][0]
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
                task = TaskEvidence(
                    execution,
                    ExecutionSource(
                        Source("execution", ""), capture_request=True
                    ),
                    session,
                )
                record_recall(
                    backend,
                    expected_recall["payload"]["query"],
                    hits,
                    operation_id=expected_recall["operation_id"],
                    session_id=session,
                    run_id=task.run_id,
                )
                task.context(
                    None,
                    expected_context["payload"]["request"]["text"],
                    None,
                    [
                        {
                            "injected": expected_context["payload"]["memories"][
                                0
                            ]["injected"],
                            "sources": [origin],
                        }
                    ],
                    complete=True,
                )
            task.context(None, "retained request", None, [])
        finally:
            self.assertTrue(backend.close())
            self.assertTrue(execution.close())

        [recall] = [json.loads(body)["events"][0] for body in backend_batches]
        context, malformed = [
            json.loads(body)["events"][0] for body in execution_batches
        ]
        backend_position = self.check_stream_position(recall, 0)
        execution_position = self.check_stream_position(context, 0)
        self.assertNotEqual(backend_position[0], execution_position[0])
        self.assertEqual(
            self.check_stream_position(malformed, 1), execution_position
        )
        self.assertEqual(
            recall,
            self.with_stream_position(expected_recall, backend_position, 0),
        )
        self.assertEqual(
            context,
            self.with_stream_position(expected_context, execution_position, 0),
        )
        self.assertEqual(malformed["run_id"], context["run_id"])
        self.assertNotEqual(
            malformed["payload"]["invocation_id"],
            context["payload"]["invocation_id"],
        )
        self.assertEqual(
            malformed["payload"]["request"],
            {"status": "available", "text": "retained request"},
        )
        self.assertEqual(malformed["payload"]["memories"], [])
        self.assertEqual(malformed["payload"]["mapping_coverage"], "unknown")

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
        self.assertEqual(len(batches), len(expected))
        position = self.check_stream_position(
            json.loads(batches[0])["events"][0], 0
        )
        for sequence, (body, expected_event) in enumerate(
            zip(batches, expected, strict=True)
        ):
            batch = json.loads(body)
            [observed] = batch["events"]
            self.assertEqual(
                self.check_stream_position(observed, sequence), position
            )
            self.assertEqual(
                batch,
                {
                    "schema_version": fixture["schema_version"],
                    "events": [
                        self.with_stream_position(
                            expected_event, position, sequence
                        )
                    ],
                },
            )
