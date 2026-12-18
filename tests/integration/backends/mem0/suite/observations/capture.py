"""Verify observed commits and ordering around actual Mem0 SDK instrumentation."""

from collections.abc import Callable
from unittest.mock import patch

from benchmark_agent.memory.store import Memory
from qdrant_client.models import UpdateResult

from backends.mem0.suite.native.lifecycle import (
    HISTORY,
    ORIGINAL,
    QUESTION,
    UPDATED,
    history_events,
)
from backends.mem0.suite.native.queries import search_hits
from backends.mem0.suite.native.vector_order import point_versions
from backends.mem0.suite.observations.extraction import (
    observe_extraction_responses,
)
from backends.mem0.suite.observations.observer import observe_native
from benchmarks.inputs.json_fields import items, record, text


def verify_capture(store: Memory, collection: str) -> dict[str, object]:
    """Check native evidence, ambiguous write receipts and partial deletion."""
    client = store.vector_store.client
    upsert: Callable[..., UpdateResult] = client.upsert
    lost = OSError("controlled Qdrant update receipt loss")
    history_error = OSError("controlled SQLite history failure")
    lose_receipt = False

    def native_upsert(*args: object, **kwargs: object) -> UpdateResult:
        receipt = upsert(*args, **kwargs)
        assert receipt.status.value == "completed"
        if lose_receipt:
            raise lost
        return receipt

    def add(body: str, session: str) -> list[object]:
        result = store.add(
            body,
            user_id=HISTORY,
            run_id=session,
            metadata={"history_id": HISTORY},
            infer=True,
        )
        return items(record(result)["results"])

    with (
        patch.object(client, "upsert", side_effect=native_upsert),
        observe_extraction_responses(store) as replies,
        observe_native(store) as capture,
    ):
        (created,) = add(ORIGINAL, "first-session")
        native_id = text(record(created)["id"])
        original = text(record(created)["memory"])
        stored = record(store.get(native_id))
        assert "west" in original.lower() and stored["memory"] == original

        with patch.object(store.llm.config, "max_tokens", 1):
            assert add(UPDATED, "truncated-session") == []
        assert add("Hello.", "empty-session") == []
        assert client.count(collection_name=collection, exact=True).count == 1
        assert history_events(store, native_id) == ["ADD"]
        normal, truncated, empty = replies
        assert (
            normal.finish == "stop"
            and normal.summary()["returned_records"] == 1
        )
        assert (
            truncated.finish == "length"
            and truncated.summary()["schema_valid"] is False
        )
        assert (
            empty.finish == "stop" and empty.summary()["returned_records"] == 0
        )

        before_recall = search_hits(store, HISTORY, QUESTION)
        assert [(row["id"], row["memory"]) for row in before_recall] == [
            (native_id, original)
        ]
        initial, _ = point_versions(client, collection, native_id)
        metadata_update = client.set_payload(
            collection_name=collection,
            payload={"capture_review": "metadata-only update"},
            points=[native_id],
            wait=True,
        )
        assert metadata_update.status.value == "completed"
        before, _ = point_versions(client, collection, native_id)
        assert before > initial
        (metadata_recall,) = search_hits(store, HISTORY, QUESTION)
        assert metadata_recall["id"] == native_id
        assert metadata_recall["memory"] == original
        assert metadata_recall["created_at"] == stored["created_at"]
        assert metadata_recall["updated_at"] == stored["updated_at"]
        assert record(metadata_recall["metadata"])["capture_review"] == (
            "metadata-only update"
        )
        lose_receipt = True
        try:
            store.update(native_id, text=original)
        except OSError as error:
            assert error is lost
        else:
            raise AssertionError("Mem0 did not propagate the lost receipt")
        after, _ = point_versions(client, collection, native_id)
        assert after > before
        assert history_events(store, native_id) == ["ADD"]
        after_recall = search_hits(store, HISTORY, QUESTION)
        assert [(row["id"], row["memory"]) for row in after_recall] == [
            (native_id, original)
        ]

        with patch.object(store.db, "add_history", side_effect=history_error):
            try:
                store.delete(native_id)
            except OSError as error:
                assert error is history_error
            else:
                raise AssertionError(
                    "Mem0 did not propagate the SQLite failure"
                )
        assert store.vector_store.get(native_id) is None
        assert history_events(store, native_id) == ["ADD"]

    assert capture.drained
    effects = [
        event
        for event in capture.observations
        if record(event["payload"])["kind"] == "mutation"
    ]
    written, deleted = effects
    failures = [
        event
        for event in capture.observations
        if record(event["payload"]).get("name") == "memory"
    ]
    assert any(
        failure["operation_id"] == deleted["operation_id"]
        and record(failure["payload"])["status"] == "failed"
        for failure in failures
    )
    (origin,) = [
        event
        for event in capture.observations
        if record(event["payload"]).get("name") == "extract"
        and event["operation_id"] == written["operation_id"]
    ]
    assert origin["session_id"] == written["session_id"] == "first-session"
    assert record(origin["payload"])["status"] == "returned"
    assert written["payload"] == {
        "kind": "mutation",
        "extraction_event_id": origin["event_id"],
        "change": "write",
        "native_id": native_id,
        "text": original,
        "native_times": {
            "created_at": stored["created_at"],
            "updated_at": stored["updated_at"],
        },
    }
    assert deleted["payload"] == {
        "kind": "mutation",
        "change": "delete",
        "text": None,
        "native_id": native_id,
    }
    recalls = [
        record(event["payload"])
        for event in capture.observations
        if record(event["payload"])["kind"] == "retrieval"
    ]
    expected_hit = [
        {"native_id": native_id, "text": original, "native_revision": None}
    ]
    assert [recall["hits"] for recall in recalls] == [expected_hit] * 3
    assert {report["reason"] for report in capture.gaps} == {"capture_failed"}
    return {
        "inferred_write": normal.summary(),
        "truncated_extraction": truncated.summary(),
        "valid_empty_extraction": empty.summary(),
        "metadata_only_update_preserved_text_and_timestamps": True,
        "native_update_committed_before_receipt_loss": True,
        "native_delete_committed_before_history_failure": True,
        "original_errors_preserved": True,
        "observations": capture.observations,
        "gap_reports": capture.gaps,
    }
