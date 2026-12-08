"""Verify an exact native update and delete across Qdrant restarts."""

import json
from pathlib import Path
from unittest.mock import patch

from memscope import Collector
from qdrant_client.models import UpdateResult
from replay.memory.store import Memory, recall
from replay.memory.writes import observe_writes

from benchmarks.inputs.json_fields import items, record, text

HISTORY = "control-history"
OTHER_HISTORY = "other-history"
QUESTION = "Where does the deployment run?"
ORIGINAL = "The deployment runs in the west region."
UPDATED = "The deployment runs in the east region."
CONTROL = "The deployment runs in the north region."


def history_events(store: Memory, native_id: str) -> list[str]:
    """Read the ordered operations in Mem0's separate SQLite history."""
    return [
        text(record(entry)["event"])
        for entry in items(store.history(native_id))
    ]


def add_record(
    store: Memory, body: str, scope: str, *, user_id: str = HISTORY
) -> str:
    """Create a native record directly so its text and identity are controlled."""
    added = store.add(
        body,
        user_id=user_id,
        run_id="native-session",
        metadata={"history_id": scope},
        infer=False,
    )
    (result,) = items(record(added)["results"])
    return text(record(result)["id"])


def delete_with_history_failure(
    store: Memory, native_id: str
) -> dict[str, object]:
    """Observe a real Qdrant deletion followed by an injected SQLite write error."""
    client = store.vector_store.client
    native_delete = client.delete
    receipts: list[str] = []
    original_events = history_events(store, native_id)

    def capture_receipt(*args: object, **kwargs: object) -> UpdateResult:
        receipt: UpdateResult = native_delete(*args, **kwargs)
        assert kwargs.get("wait", True) is True
        receipts.append(receipt.status.value)
        return receipt

    fault = OSError("controlled SQLite history failure")
    with (
        patch.object(client, "delete", capture_receipt),
        patch.object(store.db, "add_history", side_effect=fault),
    ):
        try:
            store.delete(native_id)
        except OSError as raised:
            assert raised is fault
        else:
            raise AssertionError(
                "Mem0 did not raise the SQLite history failure"
            )

    assert receipts == ["completed"]
    assert store.vector_store.get(native_id) is None
    assert history_events(store, native_id) == original_events
    return {
        "receipt": receipts[0],
        "point_absent": True,
        "sqlite_events": original_events,
        "exception_preserved": True,
    }


def run(store: Memory, stage: str, identities: Path) -> dict[str, object]:
    """Verify the native operation for this phase and preserve IDs across restarts."""
    if stage == "update":
        control_id = add_record(store, CONTROL, OTHER_HISTORY)
        observations: list[dict[str, object]] = []

        def receive(batch: bytes) -> bool:
            observations.extend(
                map(record, items(record(json.loads(batch))["events"]))
            )
            return True

        collector = Collector(receive)
        writes: dict[str, tuple[str, str]] = {}
        try:
            with observe_writes(
                store.vector_store.client,
                store.vector_store.collection_name,
                collector,
                writes,
                "native-session",
            ):
                native_id = add_record(store, ORIGINAL, HISTORY)
                before = record(store.get(native_id))
                assert before["memory"] == ORIGINAL
                assert history_events(store, native_id) == ["ADD"]
                store.update(native_id, text=UPDATED)
        finally:
            assert collector.close()
        point = store.vector_store.get(native_id)
        assert point is not None
        assert point.payload["data"] == UPDATED
        assert point.payload["user_id"] == HISTORY
        assert point.payload["run_id"] == "native-session"
        assert point.payload["history_id"] == HISTORY
        assert history_events(store, native_id) == ["ADD", "UPDATE"]
        created, updated = observations
        assert record(created["payload"])["native_times"] == {
            "created_at": before["created_at"],
            "updated_at": before["updated_at"],
        }
        assert record(updated["payload"])["native_times"] == {
            "created_at": before["created_at"],
            "updated_at": point.payload["updated_at"],
        }
        assert record(updated["payload"])["native_id"] == native_id
        assert point.payload["updated_at"] != before["updated_at"]

        identities.write_text(
            json.dumps({"native": native_id, "control": control_id}),
            encoding="utf-8",
        )
        return {
            "native_id": native_id,
            "sqlite_events": history_events(store, native_id),
            "scope_retained": True,
            "observations": observations,
        }

    ids = record(json.loads(identities.read_text(encoding="utf-8")))
    native_id, control_id = text(ids["native"]), text(ids["control"])
    controlled = store.search(
        QUESTION,
        filters={"user_id": HISTORY, "history_id": OTHER_HISTORY},
        top_k=3,
    )
    (control,) = items(record(controlled)["results"])
    assert (
        record(control)["id"] == control_id
        and record(control)["memory"] == CONTROL
    )
    wrong_user = store.search(
        QUESTION,
        filters={"user_id": "other-user", "history_id": HISTORY},
        top_k=3,
    )
    assert items(record(wrong_user)["results"]) == []
    hits = recall(store, HISTORY, QUESTION, {})

    if stage == "delete":
        assert [(hit["native_id"], hit["text"]) for hit in hits] == [
            (native_id, UPDATED)
        ]
        assert history_events(store, native_id) == ["ADD", "UPDATE"]
        store.delete(native_id)

    assert store.vector_store.get(native_id) is None
    events = history_events(store, native_id)
    assert events == ["ADD", "UPDATE", "DELETE"]
    if stage == "verify":
        assert hits == []
    return {
        "native_id": native_id,
        "sqlite_events": events,
        "point_absent": True,
        "other_scope_retained": True,
        "wrong_user_excluded": True,
    }
