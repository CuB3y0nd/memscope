"""Verify capture around real native calls and controlled extraction outcomes."""

import json
from collections.abc import Callable
from threading import Event
from unittest.mock import patch

from memscope import Collector, RecallHit
from qdrant_client.models import UpdateResult
from replay.ingestion import ingest
from replay.memory.store import Memory, recall
from replay.memory.writes import observe_writes

from benchmarks.inputs.json_fields import items, record
from benchmarks.inputs.schema import DatasetRef, History, Message, Session
from suite.native.lifecycle import (
    HISTORY,
    ORIGINAL,
    QUESTION,
    UPDATED,
    delete_with_history_failure,
    history_events,
)
from suite.native.vector_order import point_versions
from suite.observations.extraction import observe_extraction_responses


def verify_capture(store: Memory, collection: str) -> dict[str, object]:
    """Check capture across normal calls, pressure, and uncertain native writes."""

    def capture(
        content: str, session_id: str
    ) -> tuple[dict[str, tuple[str, str]], int, list[dict[str, object]]]:
        batches: list[bytes] = []

        def send(batch: bytes) -> bool:
            batches.append(batch)
            return True

        history = History(
            DatasetRef("native-control", "", "", ""),
            HISTORY,
            (
                Session(
                    session_id,
                    None,
                    (Message("input", "user", None, content, "control"),),
                ),
            ),
        )
        collector = Collector(send)
        try:
            writes, added = ingest(store, collection, history, collector)
        finally:
            drained = collector.close()
        assert drained
        events = [
            record(event)
            for batch in batches
            for event in items(record(json.loads(batch))["events"])
            if record(record(event)["payload"])["kind"] == "mutation"
        ]
        return writes, added, events

    with observe_extraction_responses(store) as replies:
        writes, added, events = capture(ORIGINAL, "write")
        assert added == len(writes) == len(events) == 1
        native_id, (event_id, body) = next(iter(writes.items()))
        stored = store.get(native_id)
        assert "west" in body.lower() and stored["memory"] == body
        assert events[0]["event_id"] == event_id
        assert events[0]["payload"] == {
            "kind": "mutation",
            "native_id": native_id,
            "text": body,
            "native_times": {
                "created_at": stored["created_at"],
                "updated_at": stored["updated_at"],
            },
        }
        assert history_events(store, native_id) == ["ADD"]
        (normal,) = replies
        replies.clear()
        assert (
            normal.finish == "stop"
            and normal.summary()["returned_records"] == 1
        )

        with patch.object(store.llm.config, "max_tokens", 1):
            assert capture(UPDATED, "truncated") == ({}, 0, [])
        (truncated,) = replies
        replies.clear()
        assert truncated.finish == "length"
        assert truncated.summary()["schema_valid"] is False

        assert capture("Hello.", "greeting") == ({}, 0, [])
        (empty,) = replies
        assert (
            empty.finish == "stop" and empty.summary()["returned_records"] == 0
        )

    assert (
        store.vector_store.client.count(
            collection_name=collection, exact=True
        ).count
        == 1
    )
    expected = [
        {"native_id": native_id, "text": body, "mutation_event_id": event_id}
    ]
    assert recall(store, HISTORY, QUESTION, writes) == expected
    pressured = verify_pressured_recall(store, writes)
    assert pressured == expected
    uncertain_update = verify_update_receipt_loss(
        store, collection, native_id, writes
    )

    return {
        "inferred_write": {
            "model_response": normal.summary(),
            "native_id": native_id,
            "event_id": event_id,
        },
        "truncated_extraction": truncated.summary(),
        "valid_empty_extraction": empty.summary(),
        "recall": {
            "native_calls_under_pressure": 1,
            "same_result": True,
            "capture_gap_reported": True,
        },
        "update_receipt_loss": uncertain_update,
        "partial_delete": delete_with_history_failure(store, native_id),
    }


def verify_update_receipt_loss(
    store: Memory,
    collection: str,
    native_id: str,
    writes: dict[str, tuple[str, str]],
) -> dict[str, object]:
    """Lose the receipt of a committed same-text update on a disposable store.

    Check the new native version independently. The caller still receives the
    original error, while the following recall returns text without asserting
    that it came from the earlier observed write.
    """
    _, body = writes[native_id]
    client = store.vector_store.client
    before, _ = point_versions(client, collection, native_id)
    upsert: Callable[..., UpdateResult] = client.upsert
    lost = OSError("controlled Qdrant update receipt loss")
    observations: list[dict[str, object]] = []
    reports: list[dict[str, object]] = []

    def receive(batch: bytes) -> bool:
        packet = record(json.loads(batch))
        observations.extend(map(record, items(packet["events"])))
        reports.extend(map(record, items(packet.get("gaps", []))))
        return True

    def lose_receipt(*args: object, **kwargs: object) -> UpdateResult:
        assert upsert(*args, **kwargs).status.value == "completed"
        raise lost

    collector = Collector(receive)
    try:
        with (
            patch.object(
                client, "upsert", side_effect=lose_receipt
            ) as captured_call,
            observe_writes(
                client, collection, collector, writes, "native-session"
            ),
        ):
            try:
                store.update(native_id, text=body)
            except OSError as raised:
                assert raised is lost
            else:
                raise AssertionError("Mem0 did not propagate the lost receipt")
        captured_call.assert_called_once()
        after, _ = point_versions(client, collection, native_id)
        assert after > before
        assert history_events(store, native_id) == ["ADD"]
        hits = recall(store, HISTORY, QUESTION, writes)
        assert hits == [
            {"native_id": native_id, "text": body, "mutation_event_id": None}
        ]
        assert collector.record_recall(QUESTION, hits) is not None
    finally:
        assert collector.close()

    [observed] = observations
    assert observed["payload"] == {
        "kind": "retrieval",
        "query": QUESTION,
        "hits": hits,
    }
    assert observed["sequence"] == "1"
    [report] = reports
    assert report["reason"] == "capture_failed"
    assert report["first_sequence"] == report["last_sequence"] == "0"
    return {
        "version_advanced": True,
        "history_events": ["ADD"],
        "exception_preserved": True,
        "observations": observations,
        "gap_reports": reports,
    }


def verify_pressured_recall(
    store: Memory, writes: dict[str, tuple[str, str]]
) -> list[RecallHit]:
    """Check one real scoped recall while the observation queue is full."""
    started, release = Event(), Event()
    batches: list[bytes] = []

    def send(batch: bytes) -> bool:
        started.set()
        if not release.wait(timeout=30):
            return False
        batches.append(batch)
        return True

    collector = Collector(send, capacity=1)
    try:
        assert collector.offer({"kind": "control"}, None) is not None
        assert started.wait(timeout=5)
        assert collector.offer({"kind": "control"}, None) is not None
        with patch.object(store, "search", wraps=store.search) as search:
            hits = recall(store, HISTORY, QUESTION, writes)
            assert collector.record_recall(QUESTION, hits) is None
            search.assert_called_once_with(
                QUESTION,
                filters={"user_id": HISTORY, "history_id": HISTORY},
                top_k=3,
            )
    finally:
        release.set()
        drained = collector.close()
    assert drained
    packets = [record(json.loads(batch)) for batch in batches]
    observations = [
        record(event) for packet in packets for event in items(packet["events"])
    ]
    assert [event["payload"] for event in observations] == [
        {"kind": "control"}
    ] * 2
    assert [event["sequence"] for event in observations] == ["0", "1"]
    [report] = [
        record(gap)
        for packet in packets
        for gap in items(packet.get("gaps", []))
    ]
    assert report["reason"] == "queue_full"
    assert report["first_sequence"] == report["last_sequence"] == "2"
    return hits
