"""Verify a quiescent Mem0 baseline and independent restored copies."""

import hashlib
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

import httpx
from qdrant_client import QdrantClient
from qdrant_client.models import VectorStructOutput
from replay.memory.store import Memory, connect_store, open_store, recall
from replay.profile import PROFILE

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
_FIRST_COPY_TURN = "This turn belongs to the first restored copy."
_SECOND_COPY_TURN = "This turn belongs to the second restored copy."
_SECOND_COPY_MEMORY = "The deployment runs in the south region."


@dataclass(frozen=True)
class _RecordState:
    payload: dict[str, object]
    vector: VectorStructOutput
    history: list[dict[str, object]]
    recent_messages: list[dict[str, object]]


@dataclass(frozen=True)
class _SnapshotFile:
    path: Path
    digest: str

    def verify(self) -> None:
        """Check the frozen file against its captured digest."""
        assert _digest(self.path) == self.digest

    def report(self) -> dict[str, str | int]:
        """Describe the file checked by this native qualification."""
        return {"sha256": self.digest, "byte_length": self.path.stat().st_size}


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


@contextmanager
def _restore_copy(
    http: httpx.Client,
    collection: str,
    frozen_vectors: _SnapshotFile,
    frozen_history: _SnapshotFile,
    ollama_url: str,
    qdrant_port: int,
) -> Iterator[Memory]:
    """Restore a fresh native collection and a byte-exact SQLite copy."""
    frozen_vectors.verify()
    frozen_history.verify()
    _restore_vectors(
        http, collection, frozen_vectors.path, frozen_vectors.digest
    )
    history = frozen_history.path.with_name(f"{collection}.sqlite")
    with frozen_history.path.open("rb") as original, history.open("xb") as copy:
        shutil.copyfileobj(original, copy)
    assert _digest(history) == frozen_history.digest
    with closing(
        connect_store(history, ollama_url, qdrant_port, collection)
    ) as store:
        yield store


class _FixtureEmbeddingClient:
    """Serve a controlled vector at the model client's public boundary."""

    def __init__(self, *, host: str) -> None:
        """Accept the configured provider origin without opening a connection."""

    def embed(self, *, model: str, input: str) -> dict[str, list[list[float]]]:
        """Return a nearby but text-specific vector for native recall."""
        assert model == PROFILE["embedding"]["tag"]
        offset = hashlib.sha256(input.encode()).digest()[0] / 1024
        vector = [1.0, offset] + [0.0] * (
            PROFILE["embedding"]["dimensions"] - 2
        )
        return {"embeddings": [vector]}

    def list(self) -> dict[str, list[dict[str, str]]]:
        """Declare the one embedding model supported by this control."""
        return {"models": [{"name": PROFILE["embedding"]["tag"]}]}


def _assert_recall(store: Memory, native_id: str, expected: str) -> None:
    hits = recall(store, _SCOPE, lifecycle.QUESTION, {})
    assert [(hit["native_id"], hit["text"]) for hit in hits] == [
        (native_id, expected)
    ]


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


def _write_copy(
    store: Memory, native_id: str, memory: str, turn: str
) -> tuple[int, _RecordState]:
    """Apply and verify a copy's independent memory and session writes."""
    position = _update(store, native_id, memory)
    store.db.save_messages([{"role": "user", "content": turn}], _SCOPE)
    state = _read_state(store, native_id)
    assert state.payload["data"] == memory
    assert state.history[-1]["new_memory"] == memory
    assert [message["content"] for message in state.recent_messages] == [
        _EARLY_TURN,
        turn,
    ]
    return position, state


def verify_snapshot(
    scratch: Path,
    ollama_url: str,
    qdrant_port: int,
    *,
    fixture_embeddings: bool = False,
) -> dict[str, object]:
    """Qualify a paired native snapshot on a quiescent, single-writer instance.

    Args:
        scratch: Isolated directory for source, backup, and restored files.
        ollama_url: Pinned local model endpoint.
        qdrant_port: Disposable native vector store port.
        fixture_embeddings: Supply fixed-dimension local test vectors for a
            storage-only check without accessing the model endpoint.

    Returns:
        Evidence from restoring the exact pair twice, applying independent
        writes, exposing a mismatched pair, and recreating a collection.
    """
    source_history = scratch / "snapshot-source.sqlite"
    baseline_history_path = scratch / "snapshot-baseline.sqlite"
    baseline_vectors_path = scratch / "snapshot-baseline.snapshot"
    with (
        patch("mem0.embeddings.ollama.Client", _FixtureEmbeddingClient)
        if fixture_embeddings
        else nullcontext(),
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
        other_history_id = lifecycle.add_record(
            source, lifecycle.ORIGINAL, lifecycle.OTHER_HISTORY
        )
        other_user_id = lifecycle.add_record(
            source, lifecycle.ORIGINAL, _SCOPE, user_id=lifecycle.OTHER_HISTORY
        )
        assert len({native_id, other_history_id, other_user_id}) == 3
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
        vector_digest = _save_vectors(
            client, http, collection, baseline_vectors_path
        )
        _backup_history(source_history, baseline_history_path)
        frozen_vectors = _SnapshotFile(baseline_vectors_path, vector_digest)
        frozen_history = _SnapshotFile(
            baseline_history_path, _digest(baseline_history_path)
        )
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

        copy_collection = f"{collection}_first"
        second_collection = f"{collection}_second"
        with (
            _restore_copy(
                http,
                copy_collection,
                frozen_vectors,
                frozen_history,
                ollama_url,
                qdrant_port,
            ) as restored,
            _restore_copy(
                http,
                second_collection,
                frozen_vectors,
                frozen_history,
                ollama_url,
                qdrant_port,
            ) as second,
        ):
            for copy in (restored, second):
                assert _read_state(copy, native_id) == baseline
                assert copy.vector_store.get(other_history_id) is not None
                assert copy.vector_store.get(other_user_id) is not None

            # Use one restored copy for extra native searches and hold the other
            # for the same subsequent recall from the same frozen state.
            for _ in range(3):
                _assert_recall(restored, native_id, lifecycle.ORIGINAL)

            for copy, copy_name in (
                (restored, copy_collection),
                (second, second_collection),
            ):
                assert _read_state(copy, native_id) == baseline
                _assert_recall(copy, native_id, lifecycle.ORIGINAL)
                assert _read_state(copy, native_id) == baseline
                assert (
                    point_versions(
                        copy.vector_store.client, copy_name, native_id
                    )[0]
                    == baseline_version
                )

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

            restored_position, updated_copy = _write_copy(
                restored, native_id, lifecycle.CONTROL, _FIRST_COPY_TURN
            )
            assert _read_state(second, native_id) == baseline
            _assert_recall(second, native_id, lifecycle.ORIGINAL)

            second_position, _ = _write_copy(
                second, native_id, _SECOND_COPY_MEMORY, _SECOND_COPY_TURN
            )
            assert _read_state(restored, native_id) == updated_copy
            _assert_recall(restored, native_id, lifecycle.CONTROL)
            _assert_recall(second, native_id, _SECOND_COPY_MEMORY)
            assert _read_state(source, native_id) == after_snapshot

        frozen_vectors.verify()
        frozen_history.verify()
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
        "restored_baseline_point_version": baseline_version,
        "restored_update_position": restored_position,
        "second_restored_update_position": second_position,
        "same_name_recreated_write_position": recreated_position,
        "embedding_source": "fixture" if fixture_embeddings else "ollama",
        "artifacts": {
            "qdrant": frozen_vectors.report(),
            "sqlite": frozen_history.report(),
        },
        "paired_native_readback_matched": True,
        "mismatched_sqlite_history_detected": True,
        "source_and_artifacts_unchanged_by_copy_update": True,
        "restored_copies": 2,
        "scoped_recall_verified_in_both_copies": True,
        "repeated_search_preserved_observed_native_state": True,
        "copy_writes_and_recent_messages_isolated": True,
    }
