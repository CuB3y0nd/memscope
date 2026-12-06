"""Verify an exact native update and delete across Qdrant restarts."""

import json
from pathlib import Path
from unittest.mock import patch

from qdrant_client.models import UpdateResult
from replay.memory import Memory, recall

from benchmarks.inputs import items, record, text

HISTORY = "control-history"
OTHER_HISTORY = "other-history"
QUESTION = "Where does the deployment run?"
ORIGINAL = "The deployment runs in the west region."
UPDATED = "The deployment runs in the east region."
CONTROL = "The deployment runs in the north region."


def history_events(store: Memory, native_id: str) -> list[str]:
    """Read the ordered operations in Mem0's separate SQLite history."""
    return [text(record(entry)["event"]) for entry in items(store.history(native_id))]


def add_record(store: Memory, body: str, scope: str) -> str:
    """Create a native record directly so its text and identity are controlled."""
    added = store.add(
        body,
        user_id=HISTORY,
        run_id="native-session",
        metadata={"history_id": scope},
        infer=False,
    )
    (result,) = items(record(added)["results"])
    return text(record(result)["id"])


def delete_with_history_failure(store: Memory, native_id: str) -> dict[str, object]:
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
            raise AssertionError("Mem0 did not raise the SQLite history failure")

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
        native_id = add_record(store, ORIGINAL, HISTORY)
        control_id = add_record(store, CONTROL, OTHER_HISTORY)
        assert store.get(native_id)["memory"] == ORIGINAL
        assert history_events(store, native_id) == ["ADD"]

        store.update(native_id, text=UPDATED)
        point = store.vector_store.get(native_id)
        assert point is not None
        assert point.payload["data"] == UPDATED
        assert point.payload["user_id"] == HISTORY
        assert point.payload["run_id"] == "native-session"
        assert point.payload["history_id"] == HISTORY
        assert history_events(store, native_id) == ["ADD", "UPDATE"]

        identities.write_text(
            json.dumps({"native": native_id, "control": control_id}), encoding="utf-8"
        )
        return {
            "native_id": native_id,
            "sqlite_events": history_events(store, native_id),
            "scope_retained": True,
        }

    ids = record(json.loads(identities.read_text(encoding="utf-8")))
    native_id, control_id = text(ids["native"]), text(ids["control"])
    controlled = store.search(
        QUESTION, filters={"user_id": HISTORY, "history_id": OTHER_HISTORY}, top_k=3
    )
    (control,) = items(record(controlled)["results"])
    assert record(control)["id"] == control_id and record(control)["memory"] == CONTROL
    wrong_user = store.search(
        QUESTION, filters={"user_id": "other-user", "history_id": HISTORY}, top_k=3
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
