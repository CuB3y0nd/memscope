"""Verify cold-copy admission, index preservation and cleanup on rejection."""

import hashlib
import json
import shutil
from contextlib import closing
from dataclasses import replace
from functools import partial
from pathlib import Path
from unittest.mock import patch

import pytest
from benchmark_agent.memory.store import Memory, open_store
from benchmark_agent.profile import PROFILE
from qdrant_client.models import Distance, VectorParams

from backends.mem0.suite.native import lifecycle
from backends.mem0.suite.native.queries import search_hits
from benchmarks.inputs.json_fields import record
from benchmarks.runner.mem0.paired import (
    PairedSnapshot,
    WorkloadBinding,
    capture_pair,
    restore_pair,
)


def assert_recall(store: Memory, native_id: str, expected: str) -> None:
    """Require the original scoped query to return exactly the expected record."""
    hits = search_hits(store, lifecycle.HISTORY, lifecycle.QUESTION)
    assert [(hit["id"], hit["memory"]) for hit in hits] == [
        (native_id, expected)
    ]


def _copy_baseline(artifact: PairedSnapshot, directory: Path) -> PairedSnapshot:
    """Keep a trusted artifact intact while preparing an invalid copy."""
    shutil.copytree(artifact.directory, directory)
    return replace(artifact, directory=directory)


def _change_manifest(
    artifact: PairedSnapshot, directory: Path, field: str
) -> PairedSnapshot:
    """Keep the native bytes but clear one required manifest mapping."""
    copy = _copy_baseline(artifact, directory)
    manifest = copy.directory / "manifest.json"
    document = record(json.loads(manifest.read_bytes()))
    document[field] = {}
    content = json.dumps(document).encode()
    manifest.chmod(0o600)
    manifest.write_bytes(content)
    return replace(copy, sha256=hashlib.sha256(content).hexdigest())


def verify_rejections(
    artifact: PairedSnapshot,
    workload: WorkloadBinding,
    scratch: Path,
    restore_dir: Path,
    base_url: str,
    qdrant_port: int,
) -> None:
    """Exercise admission guards and failure after a native upload."""
    restore = partial(
        restore_pair,
        scratch=restore_dir,
        base_url=base_url,
        qdrant_port=qdrant_port,
    )
    for wrong in (
        replace(workload, history_sha256="0" * 64),
        replace(workload, scope=lifecycle.OTHER_HISTORY),
        replace(workload, session_ids=("alternate-session",)),
        replace(workload, ingestion_policy="different-batching"),
        replace(
            workload,
            embedding_source="llama.cpp"
            if workload.embedding_source == "fixture"
            else "fixture",
        ),
    ):
        with pytest.raises(ValueError, match="approved workload"):
            with restore(artifact, wrong):
                raise AssertionError("Mismatched workload was admitted")

    corrupt = _copy_baseline(artifact, scratch / "corrupted-artifact")
    corrupt_history = corrupt.directory / "history.sqlite"
    corrupt_history.chmod(0o600)
    corrupt_history.write_bytes(b"not the approved SQLite backup")
    for bad_artifact, message in (
        (replace(artifact, sha256="0" * 64), "approved digest"),
        (corrupt, "does not match its manifest"),
        (
            _change_manifest(
                artifact, scratch / "bad-runtime-artifact", "runtime"
            ),
            "running native profile",
        ),
        (
            _change_manifest(artifact, scratch / "bad-index-artifact", "index"),
            "Restored index",
        ),
    ):
        with pytest.raises(ValueError, match=message):
            with restore(bad_artifact, workload):
                raise AssertionError("A changed artifact was admitted")


def _verify_reopened_payload_indexes(
    source: Memory,
    scratch: Path,
    workload: WorkloadBinding,
    base_url: str,
    qdrant_port: int,
) -> None:
    """Reject a restore if Mem0 rebuilds a missing index when reopening it."""
    client = source.vector_store.client
    collection = source.vector_store.collection_name
    client.delete_payload_index(collection, "actor_id", wait=True)
    assert "actor_id" not in client.get_collection(collection).payload_schema
    artifact = capture_pair(
        source,
        scratch / "missing-payload-index",
        workload,
        qdrant_port,
        base_url=base_url,
    )
    collections_before = {
        item.name for item in client.get_collections().collections
    }
    restore_dir = scratch / "rejected-index-restores"
    restore_dir.mkdir()
    with pytest.raises(ValueError, match="Reopened index"):
        with restore_pair(
            artifact,
            workload,
            scratch=restore_dir,
            base_url=base_url,
            qdrant_port=qdrant_port,
        ):
            pytest.fail("Mem0 changed the payload index on restore")
    assert not list(restore_dir.iterdir())
    assert {
        item.name for item in client.get_collections().collections
    } == collections_before


def verify_preparation_guards(
    scratch: Path, base_url: str, qdrant_port: int, workload: WorkloadBinding
) -> None:
    """Keep out-of-scope fixture state out of the admitted baseline."""
    destination = scratch / "rejected-baseline"
    history = scratch / "rejected-source.sqlite"
    with (
        open_store(history, base_url, qdrant_port) as (source, _),
        closing(source),
    ):
        expected = lifecycle.add_record(
            source, lifecycle.ORIGINAL, lifecycle.HISTORY
        )
        lifecycle.add_record(
            source, lifecycle.ORIGINAL, lifecycle.OTHER_HISTORY
        )
        lifecycle.add_record(
            source,
            lifecycle.ORIGINAL,
            lifecycle.HISTORY,
            user_id=lifecycle.OTHER_HISTORY,
        )
        assert_recall(source, expected, lifecycle.ORIGINAL)
        with pytest.raises(ValueError, match="out-of-scope Qdrant point"):
            capture_pair(
                source,
                destination,
                workload,
                qdrant_port,
                base_url=base_url,
            )
        assert not destination.exists()

        source.reset()
        source.add(
            lifecycle.ORIGINAL,
            user_id=lifecycle.HISTORY,
            run_id="unapproved",
            metadata={"history_id": lifecycle.HISTORY},
            infer=False,
        )
        with pytest.raises(ValueError, match="out-of-scope Qdrant point"):
            capture_pair(
                source,
                destination,
                workload,
                qdrant_port,
                base_url=base_url,
            )
        assert not destination.exists()

        source.reset()
        lifecycle.add_record(source, lifecycle.ORIGINAL, lifecycle.HISTORY)
        source.db.save_messages(
            [{"role": "user", "content": "Unapproved conversation"}],
            f"run_id=another-session&user_id={lifecycle.HISTORY}",
        )
        with pytest.raises(ValueError, match="unapproved SQLite session"):
            capture_pair(
                source,
                destination,
                workload,
                qdrant_port,
                base_url=base_url,
            )
        assert not destination.exists()

        source.reset()
        retired = lifecycle.add_record(
            source, lifecycle.ORIGINAL, lifecycle.HISTORY
        )
        source.delete(retired)
        with pytest.raises(ValueError, match="unverified SQLite history"):
            capture_pair(
                source,
                destination,
                workload,
                qdrant_port,
                base_url=base_url,
            )
        assert not destination.exists()

        source.reset()
        entities = f"{source.vector_store.collection_name}_entities"
        native = source.vector_store.client
        native.create_collection(entities, vectors_config={})
        try:
            with pytest.raises(ValueError, match="auxiliary entity collection"):
                capture_pair(
                    source,
                    destination,
                    workload,
                    qdrant_port,
                    base_url=base_url,
                )
        finally:
            native.delete_collection(entities)
        assert not destination.exists()

        with patch.object(source.llm.config, "model", "unapproved:4b"):
            with pytest.raises(ValueError, match="approved Mem0 configuration"):
                capture_pair(
                    source,
                    destination,
                    workload,
                    qdrant_port,
                    base_url=base_url,
                )
        assert not destination.exists()

        with pytest.raises(ValueError, match="Qdrant endpoint"):
            capture_pair(source, destination, workload, 1, base_url=base_url)
        assert not destination.exists()

        _verify_reopened_payload_indexes(
            source, scratch, workload, base_url, qdrant_port
        )
        primary = source.vector_store.collection_name
        previous = native.get_collection(primary).config.params
        native.delete_collection(primary)
        native.create_collection(
            primary,
            vectors_config=VectorParams(
                size=PROFILE["embedding"]["dimensions"] + 1,
                distance=Distance.COSINE,
                on_disk=True,
            ),
            sparse_vectors_config=previous.sparse_vectors,
        )
        with pytest.raises(
            ValueError, match="primary collection vector layout"
        ):
            capture_pair(
                source,
                destination,
                workload,
                qdrant_port,
                base_url=base_url,
            )
        assert not destination.exists()
