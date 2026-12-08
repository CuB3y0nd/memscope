"""Verify capture around real native calls and controlled extraction outcomes."""

import json
from threading import Event
from unittest.mock import patch

from memscope import Collector, RecallHit
from replay.memory.store import Memory, ingest, recall

from benchmarks.inputs.json_fields import items, record
from benchmarks.inputs.schema import DatasetRef, History, Message, Session
from suite.extraction import observe_extraction_responses
from suite.lifecycle import (
    HISTORY,
    ORIGINAL,
    QUESTION,
    UPDATED,
    delete_with_history_failure,
    history_events,
)


def verify_capture(store: Memory, collection: str) -> dict[str, object]:
    """Check confirmed writes, extractor outcomes, recall under pressure and partial deletion."""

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
        "partial_delete": delete_with_history_failure(store, native_id),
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
    assert [
        record(items(record(json.loads(batch))["events"])[0])["payload"]
        for batch in batches
    ] == [
        {"kind": "control"},
        {"kind": "capture_gap", "dropped": 1},
        {"kind": "control"},
    ]
    return hits
