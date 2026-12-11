"""Verify the Mem0 write observer through its native client boundary."""

import json
from unittest.mock import Mock, call, patch

import pytest
from memscope import Collector
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, UpdateResult, UpdateStatus
from replay.memory.writes import observe_writes


@pytest.mark.parametrize("wait", [False, True])
def test_observation_preserves_native_arguments_receipts_and_errors(
    wait: bool,
) -> None:
    """Preserve native behavior and invalidate links when an update is uncertain."""
    client = Mock(spec=QdrantClient)
    native = client.upsert
    acknowledged = UpdateResult(status=UpdateStatus.ACKNOWLEDGED)
    committed = UpdateResult(status=UpdateStatus.COMPLETED)
    error = OSError("original native error")
    native.side_effect = [error, acknowledged, committed, error]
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

    writes = {
        "1": ("older-write", "Stored text"),
        "2": ("another-write", "Other text"),
    }
    collector = Collector(send)
    try:
        with observe_writes(client, "memory", collector, writes, "session"):
            with pytest.raises(OSError) as other_collection:
                client.upsert("another-collection", points)
            assert other_collection.value is error
            assert writes["1"] == ("older-write", "Stored text")
            assert client.upsert("memory", points, wait) is acknowledged
            assert "1" not in writes
            assert (
                client.upsert(collection_name="memory", points=points)
                is committed
            )
            confirmed_event, body = writes["1"]
            assert body == "Stored text"
            with pytest.raises(OSError) as raised:
                client.upsert(
                    collection_name="memory", points=points, timeout=2
                )
            assert raised.value is error
            assert writes == {"2": ("another-write", "Other text")}
        assert client.upsert is native
    finally:
        assert collector.close()

    assert client.mock_calls == [
        call.upsert("another-collection", points),
        call.upsert("memory", points, wait),
        call.upsert(collection_name="memory", points=points),
        call.upsert(collection_name="memory", points=points, timeout=2),
    ]
    packets = [json.loads(batch) for batch in batches]
    [event] = [event for packet in packets for event in packet["events"]]
    assert event["event_id"] == confirmed_event
    assert event["payload"]["native_times"] == {
        "created_at": "2026-03-09T19:00:00Z"
    }
    reports = [gap for packet in packets for gap in packet.get("gaps", [])]
    assert {report["reason"] for report in reports} == {"capture_failed"}
    assert [
        (report["first_sequence"], report["last_sequence"])
        for report in reports
    ] == [("0", "0"), ("2", "2")]
    assert event["sequence"] == "1"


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
    packet = json.loads(batch)
    assert not packet["events"]
    [report] = packet["gaps"]
    assert report["reason"] == "capture_failed"
    assert report["first_sequence"] == report["last_sequence"] == "0"


def test_gap_reporting_failure_preserves_the_native_error() -> None:
    """Expose the original failure even if the observer cannot report its gap."""
    client = Mock(spec=QdrantClient)
    original = OSError("lost receipt")
    client.upsert.side_effect = original
    points = [PointStruct(id=1, vector=[1.0], payload={"data": "Stored text"})]
    writes = {"1": ("older-write", "Stored text")}
    collector = Mock(spec=Collector)
    collector.record_gap.side_effect = RuntimeError("gap unavailable")

    with (
        observe_writes(client, "memory", collector, writes, "session"),
        pytest.raises(OSError) as raised,
    ):
        client.upsert("memory", points)

    assert raised.value is original
    assert writes == {}
    client.upsert.assert_called_once_with("memory", points)
