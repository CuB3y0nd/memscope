"""Verify the Mem0 write observer through its native client boundary."""

import json
from unittest.mock import Mock, call, patch

import pytest
from memscope import Collector
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, UpdateResult, UpdateStatus
from replay.memory.writes import observe_writes


def test_observation_preserves_native_arguments_receipts_and_errors() -> None:
    """Forward every native call once and report only the confirmed write."""
    client = Mock(spec=QdrantClient)
    native = client.upsert
    committed = UpdateResult(status=UpdateStatus.COMPLETED)
    error = OSError("original native error")
    native.side_effect = [committed, committed, error]
    points = [
        PointStruct(
            id=1,
            vector=[1.0],
            payload={
                "data": "Stored text",
                "created_at": "2026-03-09T19:00:00Z",
            },
        )
    ]
    batches: list[bytes] = []

    def send(batch: bytes) -> bool:
        batches.append(batch)
        return True

    writes: dict[str, tuple[str, str]] = {}
    collector = Collector(send)
    try:
        with observe_writes(client, "memory", collector, writes, "session"):
            assert client.upsert("memory", points, False) is committed
            assert (
                client.upsert(collection_name="memory", points=points)
                is committed
            )
            with pytest.raises(OSError) as raised:
                client.upsert(
                    collection_name="memory", points=points, timeout=2
                )
            assert raised.value is error
        assert client.upsert is native
    finally:
        assert collector.close()

    assert client.mock_calls == [
        call.upsert("memory", points, False),
        call.upsert(collection_name="memory", points=points),
        call.upsert(collection_name="memory", points=points, timeout=2),
    ]
    [batch] = batches
    [event] = json.loads(batch)["events"]
    assert event["event_id"] == writes["1"][0]
    assert event["payload"]["native_times"] == {
        "created_at": "2026-03-09T19:00:00Z"
    }


def test_observation_failure_keeps_the_native_success() -> None:
    """Report an observation gap and preserve a successful native receipt."""
    client = Mock(spec=QdrantClient)
    committed = UpdateResult(status=UpdateStatus.COMPLETED)
    client.upsert.return_value = committed
    points = [PointStruct(id=1, vector=[1.0], payload={"data": "Stored text"})]
    batches: list[bytes] = []

    def send(batch: bytes) -> bool:
        batches.append(batch)
        return True

    writes: dict[str, tuple[str, str]] = {"1": ("previous-capture", "Old text")}
    collector = Collector(send)
    try:
        with (
            observe_writes(client, "memory", collector, writes, "session"),
            patch.object(collector, "record_write", side_effect=RuntimeError),
        ):
            assert client.upsert("memory", points) is committed
    finally:
        assert collector.close()

    assert writes == {}
    client.upsert.assert_called_once_with("memory", points)
    [batch] = batches
    [event] = json.loads(batch)["events"]
    assert event["payload"] == {"kind": "capture_gap", "dropped": 1}
