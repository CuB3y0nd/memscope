"""Verify a quiescent Mem0 baseline and its restored copy."""

import hashlib
import shutil
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import httpx
from qdrant_client import QdrantClient
from qdrant_client.models import VectorStructOutput
from replay.memory.store import Memory, connect_store, open_store, recall

from benchmarks.inputs.json_fields import items, record
from suite import lifecycle
from suite.vector_order import (
    completed_positions,
    observe_receipts,
    point_versions,
)

_SCOPE = lifecycle.HISTORY
_EARLY_TURN = "This message precedes the snapshot."
_LATE_TURN = "This message follows the snapshot."


@dataclass(frozen=True)
class _RecordState:
    payload: dict[str, object]
    vector: VectorStructOutput
    history: list[dict[str, object]]
    recent_messages: list[dict[str, object]]


def _read_state(store: Memory, native_id: str) -> _RecordState:
    """Read exact vector, payload, SQLite history, and scoped recent messages."""
    (point,) = store.vector_store.client.retrieve(
        collection_name=store.vector_store.collection_name,
        ids=[native_id],
        with_payload=True,
        with_vectors=True,
    )
    assert str(point.id) == native_id and point.vector is not None
    return _RecordState(
        payload=record(point.payload),
        vector=point.vector,
        history=[record(entry) for entry in items(store.history(native_id))],
        recent_messages=[
            record(row) for row in items(store.db.get_last_messages(_SCOPE))
        ],
    )


def _backup_history(source: Path, destination: Path) -> None:
    with (
        closing(
            sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)
        ) as live,
        closing(sqlite3.connect(destination)) as backup,
    ):
        live.backup(backup)


def _digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _save_vectors(
    client: QdrantClient, http: httpx.Client, collection: str, destination: Path
) -> str:
    """Export a completed Qdrant snapshot and verify its size and checksum."""
    snapshot = client.create_snapshot(collection, wait=True)
    assert snapshot is not None
    path = (
        f"/collections/{collection}/snapshots/{quote(snapshot.name, safe='')}"
    )
    with http.stream("GET", path) as response, destination.open("xb") as file:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            file.write(chunk)
    assert destination.stat().st_size == snapshot.size
    digest = _digest(destination)
    assert snapshot.checksum is None or snapshot.checksum == digest
    return digest


def _restore_vectors(
    http: httpx.Client, collection: str, snapshot: Path, checksum: str
) -> None:
    with snapshot.open("rb") as file:
        response = http.post(
            f"/collections/{collection}/snapshots/upload",
            params={
                "wait": "true",
                "priority": "snapshot",
                "checksum": checksum,
            },
            files={"snapshot": file},
        )
    response.raise_for_status()
    assert record(response.json())["result"] is True


def _update(store: Memory, native_id: str, text: str) -> int:
    with observe_receipts(store.vector_store.client, "upsert") as receipts:
        store.update(native_id, text=text)
    (position,) = completed_positions(receipts)
    assert (
        point_versions(
            store.vector_store.client,
            store.vector_store.collection_name,
            native_id,
        )[0]
        == position
    )
    return position


def verify_snapshot(
    scratch: Path, ollama_url: str, qdrant_port: int
) -> dict[str, object]:
    """Qualify a paired native snapshot on a quiescent, single-writer instance.

    Args:
        scratch: Isolated directory for source, backup, and restored files.
        ollama_url: Pinned local model endpoint.
        qdrant_port: Disposable native vector store port.

    Returns:
        Evidence from restoring the exact pair, intentionally mismatching a
        component, and recreating a collection. The control verifies content,
        recall, and operation histories against the original source.
    """
    source_history = scratch / "snapshot-source.sqlite"
    frozen_history = scratch / "snapshot-baseline.sqlite"
    frozen_vectors = scratch / "snapshot-baseline.snapshot"
    with (
        open_store(source_history, ollama_url, qdrant_port) as (
            source,
            collection,
        ),
        closing(source),
        httpx.Client(
            base_url=f"http://127.0.0.1:{qdrant_port}",
            timeout=30,
            trust_env=False,
        ) as http,
    ):
        client = source.vector_store.client
        params = client.get_collection(collection).config.params
        assert params.shard_number == params.replication_factor == 1
        native_id = lifecycle.add_record(source, lifecycle.ORIGINAL, _SCOPE)
        source.db.save_messages(
            [{"role": "user", "content": _EARLY_TURN}], _SCOPE
        )
        baseline = _read_state(source, native_id)
        baseline_version, _ = point_versions(client, collection, native_id)
        assert baseline.payload["data"] == lifecycle.ORIGINAL
        assert baseline.history[-1]["new_memory"] == lifecycle.ORIGINAL
        assert [turn["content"] for turn in baseline.recent_messages] == [
            _EARLY_TURN
        ]

        # This disposable source has one synchronous writer, idle during both captures.
        vector_digest = _save_vectors(client, http, collection, frozen_vectors)
        _backup_history(source_history, frozen_history)
        history_digest = _digest(frozen_history)
        assert _read_state(source, native_id) == baseline
        assert (
            point_versions(client, collection, native_id)[0] == baseline_version
        )

        source_position = _update(source, native_id, lifecycle.UPDATED)
        assert baseline_version < source_position
        source.db.save_messages(
            [{"role": "user", "content": _LATE_TURN}], _SCOPE
        )
        after_snapshot = _read_state(source, native_id)

        copy_collection = f"{collection}_copy"
        _restore_vectors(http, copy_collection, frozen_vectors, vector_digest)
        restored_history = scratch / "snapshot-copy.sqlite"
        shutil.copyfile(frozen_history, restored_history)
        with closing(
            connect_store(
                restored_history, ollama_url, qdrant_port, copy_collection
            )
        ) as restored:
            assert _read_state(restored, native_id) == baseline
            hits = recall(restored, _SCOPE, lifecycle.QUESTION, {})
            assert [(hit["native_id"], hit["text"]) for hit in hits] == [
                (native_id, lifecycle.ORIGINAL)
            ]
            original_on_copy, _ = point_versions(
                restored.vector_store.client, copy_collection, native_id
            )
            assert original_on_copy == baseline_version

            mismatched_history = scratch / "snapshot-later.sqlite"
            _backup_history(source_history, mismatched_history)
            with closing(
                connect_store(
                    mismatched_history, ollama_url, qdrant_port, copy_collection
                )
            ) as mismatched:
                wrong_pair = _read_state(mismatched, native_id)
            assert wrong_pair.payload == baseline.payload
            assert wrong_pair.vector == baseline.vector
            assert wrong_pair.history == after_snapshot.history
            assert (
                wrong_pair.history[-1]["new_memory"]
                != wrong_pair.payload["data"]
            )

            restored_position = _update(restored, native_id, lifecycle.CONTROL)
            updated_copy = _read_state(restored, native_id)
            assert updated_copy.payload["data"] == lifecycle.CONTROL
            assert updated_copy.history[-1]["new_memory"] == lifecycle.CONTROL
            assert _read_state(source, native_id) == after_snapshot

        assert _digest(frozen_vectors) == vector_digest
        assert _digest(frozen_history) == history_digest
        source.reset()
        assert source.vector_store.collection_name == collection
        assert source.vector_store.get(native_id) is None
        assert lifecycle.history_events(source, native_id) == []
        with observe_receipts(source.vector_store.client, "upsert") as receipts:
            fresh_id = lifecycle.add_record(source, lifecycle.ORIGINAL, _SCOPE)
        (recreated_position,) = completed_positions(receipts)
        assert fresh_id != native_id
        assert recreated_position < source_position

    return {
        "baseline_point_version": baseline_version,
        "source_update_position": source_position,
        "restored_baseline_point_version": original_on_copy,
        "restored_update_position": restored_position,
        "same_name_recreated_write_position": recreated_position,
        "paired_native_readback_matched": True,
        "mismatched_sqlite_history_detected": True,
        "source_and_artifacts_unchanged_by_copy_update": True,
    }
