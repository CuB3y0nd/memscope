"""Verify an exact native update and delete across Qdrant restarts."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from memscope import Collector
from replay.memory.deletions import observe_deletion
from replay.memory.store import Memory, recall
from replay.memory.writes import observe_writes

from benchmarks.inputs.json_fields import integer, items, record, text
from suite.native.vector_order import (
    completed_positions,
    observe_receipts,
    point_versions,
)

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


@contextmanager
def deletion_observations(
    store: Memory, native_id: str
) -> Iterator[list[dict[str, object]]]:
    """Collect the mutation emitted by the native delete boundary."""
    observations: list[dict[str, object]] = []

    def receive(batch: bytes) -> bool:
        observations.extend(
            map(record, items(record(json.loads(batch))["events"]))
        )
        return True

    collector = Collector(receive)
    try:
        with observe_deletion(
            store.vector_store.client,
            store.vector_store.collection_name,
            collector,
            native_id,
        ):
            yield observations
    finally:
        drained = collector.close()
    assert drained


def delete_with_history_failure(
    store: Memory, native_id: str
) -> dict[str, object]:
    """Verify deletion evidence when the native vector commit precedes failure.

    Patch only the SQLite history call on the disposable store. Check that
    the vector is absent, earlier history is retained, and the caller receives
    the original error. Return the captured deletion and the checked outcome.
    """
    original_events = history_events(store, native_id)
    fault = OSError("controlled SQLite history failure")
    with (
        deletion_observations(store, native_id) as observations,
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

    [deletion] = observations
    assert deletion["payload"] == {
        "kind": "mutation",
        "change": "delete",
        "native_id": native_id,
    }
    assert store.vector_store.get(native_id) is None
    assert history_events(store, native_id) == original_events
    return {
        "receipt": "completed",
        "point_absent": True,
        "sqlite_events": original_events,
        "exception_preserved": True,
        "observation": deletion,
    }


def run(store: Memory, stage: str, identities: Path) -> dict[str, object]:
    """Verify the native operation for this phase and preserve IDs across restarts."""
    client = store.vector_store.client
    collection = store.vector_store.collection_name
    parameters = client.get_collection(collection).config.params
    assert parameters.shard_number == parameters.replication_factor == 1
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
            with (
                observe_receipts(client, "upsert") as receipts,
                observe_writes(
                    client, collection, collector, writes, "native-session"
                ),
            ):
                native_id = add_record(store, ORIGINAL, HISTORY)
                created_position, created_unscored = point_versions(
                    client, collection, native_id
                )
                before = record(store.get(native_id))
                assert before["memory"] == ORIGINAL
                assert history_events(store, native_id) == ["ADD"]
                store.update(native_id, text=UPDATED)
        finally:
            assert collector.close()
        create_operation, update_operation = completed_positions(receipts)
        updated_position, updated_unscored = point_versions(
            client, collection, native_id
        )
        assert (
            create_operation
            == created_position
            < updated_position
            == update_operation
        )
        assert created_unscored == updated_unscored == 0 < created_position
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
            json.dumps(
                {
                    "native": native_id,
                    "control": control_id,
                    "update_position": updated_position,
                }
            ),
            encoding="utf-8",
        )
        return {
            "native_id": native_id,
            "sqlite_events": history_events(store, native_id),
            "scope_retained": True,
            "observations": observations,
            "qdrant_operation_ids": {
                "create": create_operation,
                "update": update_operation,
            },
            "qdrant_point_versions": {
                "created": created_position,
                "updated": updated_position,
            },
            "qdrant_unscored_versions": {
                "created": created_unscored,
                "updated": updated_unscored,
            },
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

    deletion: dict[str, object] = {}
    vector_evidence: dict[str, object] = {}
    if stage == "delete":
        assert [(hit["native_id"], hit["text"]) for hit in hits] == [
            (native_id, UPDATED)
        ]
        assert history_events(store, native_id) == ["ADD", "UPDATE"]
        updated_position, unscored = point_versions(
            client, collection, native_id
        )
        assert updated_position == integer(ids["update_position"])
        assert unscored == 0 < updated_position
        with (
            observe_receipts(client, "delete") as receipts,
            deletion_observations(store, native_id) as observations,
        ):
            store.delete(native_id)
            try:
                store.delete(native_id)
            except ValueError:
                pass
            else:
                raise AssertionError("Deleting the missing record should fail")
        (delete_operation,) = completed_positions(receipts)
        assert updated_position < delete_operation
        vector_evidence = {
            "qdrant_point_version_after_restart": updated_position,
            "qdrant_delete_operation_id": delete_operation,
        }
        [deletion] = observations
        assert deletion["payload"] == {
            "kind": "mutation",
            "change": "delete",
            "native_id": native_id,
        }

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
        **vector_evidence,
        **({"observation": deletion} if deletion else {}),
    }
