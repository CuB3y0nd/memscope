"""Verify capture around real native calls and controlled extraction outcomes."""

import json
from threading import Event
from unittest.mock import patch

from httpx import Client, Response
from replay.collector import Collector
from replay.memory import Memory, RecallHit, ingest, recall

from benchmarks.inputs import DatasetRef, History, Message, Session, items, record, text

from .lifecycle import (
    HISTORY,
    ORIGINAL,
    QUESTION,
    UPDATED,
    delete_with_history_failure,
    history_events,
)


def verify_capture(store: Memory, collection: str) -> dict[str, object]:
    """Check confirmed writes, extractor outcomes, recall under pressure and partial deletion."""
    replies: list[dict[str, object]] = []

    def observe_response(response: Response) -> None:
        if response.is_success and response.request.url.path == "/api/chat":
            response.read()
            reply = record(response.json())
            body = text(record(reply["message"])["content"])
            try:
                extracted = items(record(json.loads(body))["memory"])
            except KeyError, ValueError:
                extracted = None
            replies.append(
                {
                    "finish": reply.get("done_reason"),
                    "returned_records": None if extracted is None else len(extracted),
                }
            )

    client: Client = store.llm.client._client
    client.event_hooks["response"].append(observe_response)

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
        assert len(replies) == 1
        events = [
            record(items(record(json.loads(batch))["events"])[0]) for batch in batches
        ]
        return writes, added, events

    try:
        writes, added, events = capture(ORIGINAL, "write")
        assert added == len(writes) == len(events) == 1
        native_id, (event_id, body) = next(iter(writes.items()))
        assert "west" in body.lower() and store.get(native_id)["memory"] == body
        assert events[0]["event_id"] == event_id
        assert events[0]["payload"] == {
            "kind": "mutation",
            "native_id": native_id,
            "text": body,
        }
        assert history_events(store, native_id) == ["ADD"]
        normal = replies.pop()

        with patch.object(store.llm.config, "max_tokens", 1):
            assert capture(UPDATED, "truncated") == ({}, 0, [])
        truncated = replies.pop()
        assert truncated["finish"] == "length"

        assert capture("Hello.", "greeting") == ({}, 0, [])
        empty = replies.pop()
        assert empty["finish"] == "stop" and empty["returned_records"] == 0
    finally:
        client.event_hooks["response"].remove(observe_response)

    assert (
        store.vector_store.client.count(collection_name=collection, exact=True).count
        == 1
    )
    expected = [{"native_id": native_id, "text": body, "mutation_event_id": event_id}]
    assert recall(store, HISTORY, QUESTION, writes) == expected
    pressured = verify_pressured_recall(store, writes)
    assert pressured == expected

    return {
        "inferred_write": {
            "model_response": normal,
            "native_id": native_id,
            "event_id": event_id,
        },
        "truncated_extraction": truncated,
        "valid_empty_extraction": empty,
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
            assert collector.offer({"kind": "recall", "hits": hits}, None) is None
            search.assert_called_once_with(
                QUESTION, filters={"user_id": HISTORY, "history_id": HISTORY}, top_k=3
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
