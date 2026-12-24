"""Verify a quiescent Mem0 baseline and independent restored copies."""

import hashlib
import json
import sqlite3
from contextlib import closing, nullcontext
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from unittest.mock import patch

import pytest
from benchmark_agent.memory.store import Memory, connect_store, open_store
from memscope_runner.fields import items, record
from qdrant_client.http.exceptions import ResponseHandlingException
from qdrant_client.models import VectorStructOutput

from backends.mem0.suite.native import lifecycle
from backends.mem0.suite.native.vector_order import (
    completed_positions,
    observe_receipts,
    point_versions,
)
from backends.mem0.suite.observations.model import FixedEmbeddingClient
from backends.mem0.suite.snapshots.admission import (
    assert_recall,
    verify_preparation_guards,
    verify_rejections,
)
from backends.mem0.suite.snapshots.entities import (
    embedding_offset,
    verify_entity_snapshot,
)
from benchmarks.runner.mem0.paired import (
    SESSION_FILE,
    WorkloadBinding,
    capture_pair,
    restore_pair,
)

_SCOPE = lifecycle.HISTORY
_SESSION = "native-session"
_MESSAGE_SCOPE = f"run_id={_SESSION}&user_id={_SCOPE}"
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
            record(row)
            for row in items(store.db.get_last_messages(_MESSAGE_SCOPE))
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


class _FixtureEmbeddingClient(FixedEmbeddingClient):
    """Keep controlled semantic distances for the native entity checks."""

    def vector(self, text: str, dimensions: int) -> list[float]:
        """Use the same known offset when capturing and restoring the state."""
        return [1.0, embedding_offset(text)] + [0.0] * (dimensions - 2)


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
    store.db.save_messages([{"role": "user", "content": turn}], _MESSAGE_SCOPE)
    state = _read_state(store, native_id)
    assert state.payload["data"] == memory
    assert state.history[-1]["new_memory"] == memory
    assert [message["content"] for message in state.recent_messages] == [
        _EARLY_TURN,
        turn,
    ]
    return position, state


def _binding(fixture_embeddings: bool) -> WorkloadBinding:
    """Describe the exact ordered seed operations of the native control."""
    history = [
        [_SCOPE, _SCOPE, lifecycle.ORIGINAL],
        [_SCOPE, "user", _EARLY_TURN],
    ]
    return WorkloadBinding(
        history_sha256=hashlib.sha256(json.dumps(history).encode()).hexdigest(),
        ingestion_policy="native-direct-add-with-explicit-session-message",
        scope=_SCOPE,
        session_ids=(_SESSION,),
        embedding_source="fixture" if fixture_embeddings else "llama.cpp",
    )


def verify_snapshot(
    scratch: Path,
    base_url: str,
    qdrant_port: int,
    *,
    fixture_embeddings: bool = False,
) -> dict[str, object]:
    """Qualify a paired native snapshot on a quiescent, single-writer instance.

    Args:
        scratch: Isolated directory for source, backup, and restored files.
        base_url: Pinned local model endpoint.
        qdrant_port: Disposable native vector store port.
        fixture_embeddings: Supply fixed-dimension local test vectors for a
            storage-only check without accessing the model endpoint.

    Returns:
        Evidence from restoring the exact pair twice, applying independent
        writes, exposing a mismatched pair, and recreating a collection.
    """
    source_history = scratch / "snapshot-source.sqlite"
    workload = _binding(fixture_embeddings)
    baseline_dir = scratch / "baseline"
    restore_dir = scratch / "restores"
    restore_dir.mkdir()
    with (
        patch("mem0.embeddings.openai.OpenAI", _FixtureEmbeddingClient)
        if fixture_embeddings
        else nullcontext(),
        open_store(source_history, base_url, qdrant_port) as (
            source,
            collection,
        ),
        closing(source),
    ):
        client = source.vector_store.client
        params = client.get_collection(collection).config.params
        assert params.shard_number == params.replication_factor == 1
        verify_preparation_guards(scratch, base_url, qdrant_port, workload)
        native_id = lifecycle.add_record(source, lifecycle.ORIGINAL, _SCOPE)
        source.db.save_messages(
            [{"role": "user", "content": _EARLY_TURN}], _MESSAGE_SCOPE
        )
        baseline = _read_state(source, native_id)
        baseline_version, _ = point_versions(client, collection, native_id)
        assert baseline.payload["data"] == lifecycle.ORIGINAL
        assert baseline.history[-1]["new_memory"] == lifecycle.ORIGINAL
        assert [turn["content"] for turn in baseline.recent_messages] == [
            _EARLY_TURN
        ]

        # This disposable source has one synchronous writer, idle during both captures.
        source_snapshots = client.list_snapshots(collection)
        sessions = scratch / "agent-sessions.sqlite"
        with closing(sqlite3.connect(sessions)) as session:
            session.execute("CREATE TABLE turns (message TEXT NOT NULL)")
            session.execute("INSERT INTO turns VALUES (?)", (_EARLY_TURN,))
            session.commit()
        artifact = capture_pair(
            source,
            baseline_dir,
            workload,
            qdrant_port,
            base_url=base_url,
            session_db=sessions,
        )
        staged = scratch / "task-sqlite"
        staged.mkdir()
        artifact.stage_sqlite(staged)
        assert (staged / "history.sqlite").read_bytes() == (
            artifact.directory / "history.sqlite"
        ).read_bytes()
        with closing(sqlite3.connect(staged / SESSION_FILE)) as copy:
            assert copy.execute("SELECT message FROM turns").fetchall() == [
                (_EARLY_TURN,)
            ]
            copy.execute("UPDATE turns SET message = ?", (_FIRST_COPY_TURN,))
            copy.commit()
        with closing(sqlite3.connect(sessions)) as original:
            assert original.execute("SELECT message FROM turns").fetchall() == [
                (_EARLY_TURN,)
            ]
        artifact.verified_manifest()
        assert client.list_snapshots(collection) == source_snapshots
        assert _read_state(source, native_id) == baseline
        assert (
            point_versions(client, collection, native_id)[0] == baseline_version
        )

        source_position = _update(source, native_id, lifecycle.UPDATED)
        assert baseline_version < source_position
        source.db.save_messages(
            [{"role": "user", "content": _LATE_TURN}], _MESSAGE_SCOPE
        )
        after_snapshot = _read_state(source, native_id)

        restore = partial(
            restore_pair,
            artifact,
            scratch=restore_dir,
            base_url=base_url,
            qdrant_port=qdrant_port,
        )
        collections = {
            item.name for item in client.get_collections().collections
        }
        verify_rejections(
            artifact, workload, scratch, restore_dir, base_url, qdrant_port
        )
        assert {
            item.name for item in client.get_collections().collections
        } == collections
        assert not list(restore_dir.iterdir())

        with (
            restore(workload) as restored,
            restore(workload) as second,
        ):
            copy_collection = restored.vector_store.collection_name
            second_collection = second.vector_store.collection_name
            assert len({collection, copy_collection, second_collection}) == 3
            for copy in (restored, second):
                assert _read_state(copy, native_id) == baseline

            # Use one restored copy for extra native searches and hold the other
            # for the same subsequent recall from the same frozen state.
            for _ in range(3):
                assert_recall(restored, native_id, lifecycle.ORIGINAL)

            for copy, copy_name in (
                (restored, copy_collection),
                (second, second_collection),
            ):
                assert _read_state(copy, native_id) == baseline
                assert_recall(copy, native_id, lifecycle.ORIGINAL)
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
                    mismatched_history, base_url, qdrant_port, copy_collection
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
            assert_recall(second, native_id, lifecycle.ORIGINAL)

            second_position, _ = _write_copy(
                second, native_id, _SECOND_COPY_MEMORY, _SECOND_COPY_TURN
            )
            assert _read_state(restored, native_id) == updated_copy
            assert_recall(restored, native_id, lifecycle.CONTROL)
            assert_recall(second, native_id, _SECOND_COPY_MEMORY)
            assert _read_state(source, native_id) == after_snapshot

        assert {
            item.name for item in client.get_collections().collections
        } == collections
        assert not list(restore_dir.iterdir())
        fault = RuntimeError("controlled restored-task failure")
        with pytest.raises(RuntimeError) as raised:
            with restore(workload) as restored_with_error:
                vectors = restored_with_error.vector_store
                entities = restored_with_error.entity_store
                assert (
                    entities.collection_name
                    == f"{vectors.collection_name}_entities"
                )
                assert entities.client is vectors.client
                assert client.collection_exists(entities.collection_name)
                raise fault
        assert raised.value is fault
        for store in (restored, second, restored_with_error):
            assert store.db is None
            with pytest.raises(
                ResponseHandlingException, match="client has been closed"
            ):
                store.vector_store.client.info()
        assert {
            item.name for item in client.get_collections().collections
        } == collections
        assert not list(restore_dir.iterdir())

        manifest = artifact.verified_manifest()
        source.reset()
        assert source.vector_store.collection_name == collection
        assert source.vector_store.get(native_id) is None
        assert lifecycle.history_events(source, native_id) == []
        with observe_receipts(source.vector_store.client, "upsert") as receipts:
            fresh_id = lifecycle.add_record(source, lifecycle.ORIGINAL, _SCOPE)
        (recreated_position,) = completed_positions(receipts)
        assert fresh_id != native_id
        assert recreated_position < source_position
        entity_report = (
            verify_entity_snapshot(scratch, base_url, qdrant_port)
            if fixture_embeddings
            else {}
        )

    return {
        **entity_report,
        "baseline_point_version": baseline_version,
        "source_update_position": source_position,
        "restored_baseline_point_version": baseline_version,
        "restored_update_position": restored_position,
        "second_restored_update_position": second_position,
        "same_name_recreated_write_position": recreated_position,
        "embedding_source": "fixture" if fixture_embeddings else "llama.cpp",
        "artifact_manifest_sha256": artifact.sha256,
        "artifacts": manifest["files"],
        "workload": asdict(workload),
        "runtime": manifest["runtime"],
        "unapproved_source_and_native_scope_denied": True,
        "restored_clients_closed": True,
        "mismatched_native_profile_denied": True,
        "wrong_physical_vector_layout_denied": True,
        "reopened_payload_index_drift_denied": True,
        "mismatched_baseline_inputs_denied": True,
        "unapproved_manifest_and_file_denied": True,
        "restore_index_mismatch_cleaned_up": True,
        "failed_restore_scope_cleaned_up": True,
        "paired_native_readback_matched": True,
        "mismatched_sqlite_history_detected": True,
        "source_and_artifacts_unchanged_by_copy_update": True,
        "restored_copies": 2,
        "scoped_recall_verified_in_both_copies": True,
        "repeated_search_preserved_observed_native_state": True,
        "copy_writes_and_recent_messages_isolated": True,
    }
