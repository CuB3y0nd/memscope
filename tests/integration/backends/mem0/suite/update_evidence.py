"""Qualify direct version transitions at the native Mem0 update boundary."""

from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from qdrant_client.models import Record
from replay.memory.store import Memory, connect_store, open_store

from benchmarks.inputs.json_fields import items, record, text
from suite.lifecycle import CONTROL, HISTORY, ORIGINAL, UPDATED, add_record
from suite.vector_order import (
    completed_positions,
    observe_receipts,
    point_versions,
)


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


def verify_update_evidence(
    scratch: Path, ollama_url: str, qdrant_port: int
) -> dict[str, object]:
    """Compare a single writer with two deterministically interleaved writers.

    Args:
        scratch: Disposable directory for the native history database.
        ollama_url: Origin of the pinned local models.
        qdrant_port: Port of the disposable Qdrant instance.

    Returns:
        Native observations for a proven transition and a counterexample to
        inferring a direct transition from an update's read and receipt alone.
    """
    history = scratch / "update-evidence.sqlite"
    with (
        open_store(history, ollama_url, qdrant_port) as (store, collection),
        closing(store),
    ):
        client = store.vector_store.client
        params = client.get_collection(collection).config.params
        assert params.shard_number == params.replication_factor == 1

        with observe_receipts(client, "upsert") as receipts:
            native_id = add_record(store, ORIGINAL, HISTORY)
        (initial,) = completed_positions(receipts)
        assert point_versions(client, collection, native_id)[0] == initial

        before, committed = _observe_update(store, native_id, UPDATED)
        assert before == ORIGINAL
        assert committed > initial

        interleaved_id = add_record(store, ORIGINAL, HISTORY)
        interleaved_initial, _ = point_versions(
            client, collection, interleaved_id
        )
        intermediate_positions: list[int] = []
        with closing(
            connect_store(history, ollama_url, qdrant_port, collection)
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
        "single_writer": {
            "observed_read_text": before,
            "observed_committed_text": UPDATED,
            "initial_point_version": initial,
            "completed_update_position": committed,
        },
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
