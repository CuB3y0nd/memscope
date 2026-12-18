"""Qualify direct version transitions at the native Mem0 update boundary."""

import json
import uuid
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from benchmark_agent.memory.store import Memory, connect_store, open_store
from memscope.capture.collector import Collector
from memscope.capture.evidence.types import NativeWrite
from memscope.capture.memory import record_write
from qdrant_client.models import Record

from backends.mem0.suite.native.lifecycle import (
    CONTROL,
    HISTORY,
    ORIGINAL,
    UPDATED,
    add_record,
)
from backends.mem0.suite.native.vector_order import (
    completed_positions,
    observe_receipts,
    point_versions,
)
from benchmarks.inputs.json_fields import items, record, text


def _observe_update(
    store: Memory,
    native_id: str,
    replacement: str,
    after_read: Callable[[], None] | None = None,
) -> tuple[str, int]:
    """Capture the existing read response and the completed primary upsert.

    The optional test callback runs after the original read has returned and
    before its result is handed back to Mem0. Independent readback happens
    after both hooks have been removed.
    """
    client = store.vector_store.client
    collection = store.vector_store.collection_name
    retrieve: Callable[..., list[Record]] = client.retrieve
    observed_texts: list[str] = []

    def observe(*args: object, **kwargs: object) -> list[Record]:
        rows = retrieve(*args, **kwargs)
        (row,) = rows
        assert row.id == native_id
        assert "version" not in row.model_dump()
        observed_texts.append(text(record(row.payload)["data"]))
        if after_read is not None:
            after_read()
        return rows

    with (
        patch.object(client, "retrieve", side_effect=observe) as read,
        observe_receipts(client, "upsert") as receipts,
    ):
        store.update(native_id, text=replacement)

    read.assert_called_once_with(
        collection_name=collection, ids=[native_id], with_payload=True
    )
    (before,) = observed_texts
    (committed,) = completed_positions(receipts)
    (readback_version, _) = point_versions(client, collection, native_id)
    assert readback_version == committed
    assert record(store.get(native_id))["memory"] == replacement
    return before, committed


def capture_single_writer_update(
    store: Memory, collector: Collector, scope_lifecycle: str
) -> dict[str, object]:
    """Send two real committed versions from a provisioned single writer.

    Use a fresh isolated store whose collection and lifecycle are already
    approved by the receiver. The additional point readback belongs to the
    control and qualifies the native receipt outside the observed call.
    """
    client = store.vector_store.client
    collection = store.vector_store.collection_name
    create_operation = str(uuid.uuid4())
    with observe_receipts(client, "upsert") as receipts:
        native_id = add_record(store, ORIGINAL, HISTORY)
    (initial,) = completed_positions(receipts)
    assert point_versions(client, collection, native_id)[0] == initial
    original = text(record(store.get(native_id))["memory"])
    assert original == ORIGINAL
    scope: NativeWrite = {
        "native_scope": collection,
        "scope_lifecycle": scope_lifecycle,
        "position": str(initial),
    }
    earlier_event = record_write(
        collector,
        native_id,
        original,
        session_id="native-session",
        operation_id=create_operation,
        native_write=scope,
    )
    assert earlier_event is not None

    update_operation = str(uuid.uuid4())
    before, committed = _observe_update(store, native_id, UPDATED)
    assert before == original and committed > initial
    later_event = record_write(
        collector,
        native_id,
        UPDATED,
        session_id="native-session",
        operation_id=update_operation,
        native_write={
            **scope,
            "position": str(committed),
            "previous": {
                "event_id": earlier_event,
                "position": str(initial),
                "text": before,
            },
        },
    )
    assert later_event is not None
    return {
        "before_event_id": earlier_event,
        "after_event_id": later_event,
        "observed_read_text": before,
        "observed_committed_text": UPDATED,
        "initial_point_version": initial,
        "completed_update_position": committed,
    }


def verify_update_evidence(
    scratch: Path, base_url: str, qdrant_port: int
) -> dict[str, object]:
    """Compare a single writer with two deterministically interleaved writers.

    Args:
        scratch: Disposable directory for the native history database.
        base_url: Origin of the pinned local models.
        qdrant_port: Port of the disposable Qdrant instance.

    Returns:
        Native observations for a proven transition and a counterexample to
        inferring a direct transition from an update's read and receipt alone.
    """
    history = scratch / "update-evidence.sqlite"
    with (
        open_store(history, base_url, qdrant_port) as (store, collection),
        closing(store),
    ):
        client = store.vector_store.client
        params = client.get_collection(collection).config.params
        assert params.shard_number == params.replication_factor == 1

        observations: list[dict[str, object]] = []

        def receive(batch: bytes) -> bool:
            observations.extend(
                map(record, items(record(json.loads(batch))["events"]))
            )
            return True

        collector = Collector(receive)
        try:
            single_writer = capture_single_writer_update(
                store, collector, str(uuid.uuid4())
            )
        finally:
            assert collector.close()
        earlier, later = observations
        assert earlier["event_id"] == single_writer["before_event_id"]
        committed_evidence = record(record(later["payload"])["native_write"])
        assert record(committed_evidence["previous"]) == {
            "event_id": earlier["event_id"],
            "position": str(single_writer["initial_point_version"]),
            "text": ORIGINAL,
        }

        interleaved_id = add_record(store, ORIGINAL, HISTORY)
        interleaved_initial, _ = point_versions(
            client, collection, interleaved_id
        )
        intermediate_positions: list[int] = []
        with closing(
            connect_store(history, base_url, qdrant_port, collection)
        ) as other:
            other_client = other.vector_store.client
            assert other_client is not client

            def replace_during_update() -> None:
                with observe_receipts(other_client, "upsert") as receipts:
                    other.update(interleaved_id, text=CONTROL)
                (intermediate,) = completed_positions(receipts)
                assert (
                    point_versions(other_client, collection, interleaved_id)[0]
                    == intermediate
                )
                assert record(other.get(interleaved_id))["memory"] == CONTROL
                intermediate_positions.append(intermediate)

            stale_read, final = _observe_update(
                store, interleaved_id, UPDATED, after_read=replace_during_update
            )

        (intermediate,) = intermediate_positions
        assert interleaved_initial < intermediate < final
        assert stale_read == ORIGINAL
        history_rows = [
            record(entry) for entry in items(store.history(interleaved_id))
        ]
        assert [row["event"] for row in history_rows] == [
            "ADD",
            "UPDATE",
            "UPDATE",
        ]
        _, other_update, primary_update = history_rows
        assert (other_update["old_memory"], other_update["new_memory"]) == (
            ORIGINAL,
            CONTROL,
        )
        assert (primary_update["old_memory"], primary_update["new_memory"]) == (
            stale_read,
            UPDATED,
        )

    return {
        "single_writer": single_writer,
        "interleaved_writers": {
            "observed_read_text": stale_read,
            "actual_prior_text": CONTROL,
            "observed_committed_text": UPDATED,
            "initial_point_version": interleaved_initial,
            "intervening_update_position": intermediate,
            "completed_update_position": final,
            "sqlite_old_text": primary_update["old_memory"],
        },
        "existing_retrieve_exposes_native_revision": False,
    }
