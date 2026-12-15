"""Verify native Mem0 entity links, recall ranking, and copy independence."""

import hashlib
import json
import shutil
from contextlib import closing
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from benchmark_agent.memory.store import Memory, connect_store, open_store
from benchmark_agent.profile import PROFILE
from qdrant_client import QdrantClient
from qdrant_client.models import Record

from backends.mem0.suite.native.queries import search_hits
from backends.mem0.suite.snapshots.paired import (
    PairedSnapshot,
    WorkloadBinding,
    capture_pair,
    restore_pair,
)
from benchmarks.inputs.json_fields import items, record, text

_SCOPE = "entity-index-history"
_SESSION = "entity-index-session"
_OTHER_SESSION = "second-entity-index-session"
_ENTITY = "North Hall"
_QUESTION = "Where is North Hall?"
_LINKED = "The spare keys are in the North Hall cabinet."
_OTHER = "The spare badges are in the main lobby."
_REVISED = "The spare keys moved to the safe."


def embedding_offset(value: str) -> float:
    """Make semantic similarity alone rank the unlinked memory first."""
    if value == _LINKED:
        return 0.4
    if value in {_QUESTION, _OTHER, _ENTITY}:
        return 0.0
    return hashlib.sha256(value.encode()).digest()[0] / 1024


def _entities(value: str) -> list[tuple[str, str]]:
    """Control the NLP boundary while using the native entity index."""
    return [("PROPER", _ENTITY)] if _ENTITY in value else []


def _seed(store: Memory) -> dict[str, str]:
    """Run native extraction with fixed model facts and native Qdrant writes."""
    facts = [{"text": body} for body in (_LINKED, _OTHER)]
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=json.dumps({"memory": facts}))
            )
        ]
    )
    with (
        patch.object(
            store.llm.client.chat.completions, "create", return_value=response
        ) as chat,
        patch(
            "mem0.memory.main.extract_entities_batch",
            side_effect=lambda rows: [_entities(row) for row in rows],
        ),
    ):
        returned = store.add(
            f"{_LINKED}\n{_OTHER}",
            user_id=_SCOPE,
            run_id=_SESSION,
            metadata={"history_id": _SCOPE},
        )
    chat.assert_called_once()
    assert chat.call_args.kwargs["model"] == PROFILE["extraction"]["name"]
    results = [record(row) for row in items(record(returned)["results"])]
    return {text(row["memory"]): text(row["id"]) for row in results}


def _scores(store: Memory) -> list[dict[str, object]]:
    """Read native scoring details for the two known memory records."""
    result = store.search(
        _QUESTION,
        filters={"user_id": _SCOPE, "history_id": _SCOPE},
        top_k=3,
        explain=True,
    )
    return [record(item) for item in items(record(result)["results"])]


def _verify_scope_guards(
    source: Memory,
    point: Record,
    workload: WorkloadBinding,
    destination: Path,
    base_url: str,
    qdrant_port: int,
) -> None:
    """Reject foreign, missing, and cross-session native relationship evidence."""
    added = source.add(
        "A meeting was added in the second authorized session.",
        user_id=_SCOPE,
        run_id=_OTHER_SESSION,
        metadata={"history_id": _SCOPE},
        infer=False,
    )
    (result,) = items(record(added)["results"])
    other_id = text(record(result)["id"])
    client = source.vector_store.client
    entity = source.entity_store.collection_name
    payload = record(point.payload)
    source_snapshots = client.list_snapshots(entity)
    linked = items(payload["linked_memory_ids"])
    invalid_payloads: tuple[dict[str, object], ...] = (
        {"user_id": "separate-user"},
        {"agent_id": "unapproved-agent"},
        {"linked_memory_ids": [other_id]},
        {"linked_memory_ids": ["unused-native-id"]},
        {"linked_memory_ids": []},
        {"linked_memory_ids": [*linked, other_id]},
        {"linked_memory_ids": [*linked, *linked]},
    )
    for invalid in invalid_payloads:
        client.overwrite_payload(
            collection_name=entity,
            payload=payload | invalid,
            points=[point.id],
            wait=True,
        )
        with pytest.raises(ValueError, match="unverified entity link"):
            capture_pair(
                source,
                destination,
                workload,
                qdrant_port,
                base_url=base_url,
            )
        assert not destination.exists()
        assert client.list_snapshots(entity) == source_snapshots


def _verify_restore_guards(
    artifact: PairedSnapshot,
    workload: WorkloadBinding,
    client: QdrantClient,
    restore_dir: Path,
    base_url: str,
    qdrant_port: int,
) -> None:
    """Validate the entity bytes and clean up after a partial native restore."""
    known_collections = {
        item.name for item in client.get_collections().collections
    }
    restore = partial(
        restore_pair,
        expected=workload,
        scratch=restore_dir,
        base_url=base_url,
        qdrant_port=qdrant_port,
    )
    corrupt_dir = restore_dir.parent / "corrupted-entity-baseline"
    shutil.copytree(artifact.directory, corrupt_dir)
    snapshot = corrupt_dir / "entities.snapshot"
    snapshot.chmod(0o600)
    snapshot.write_bytes(b"not the sealed entity snapshot")
    with pytest.raises(
        ValueError, match="does not match its manifest.*entities"
    ):
        with restore(replace(artifact, directory=corrupt_dir)):
            raise AssertionError("Corrupt entity bytes were admitted")
    assert {
        item.name for item in client.get_collections().collections
    } == known_collections
    assert not list(restore_dir.iterdir())

    post = httpx.Client.post
    fault = RuntimeError("controlled interruption after native entity upload")

    def interrupt_entity_upload(
        connection: httpx.Client, url: str, **kwargs: Any
    ) -> httpx.Response:
        """Let Qdrant create both collections before simulating failure."""
        response = post(connection, url, **kwargs)
        response.raise_for_status()
        if url.endswith("_entities/snapshots/upload"):
            assert (
                len(client.get_collections().collections)
                == len(known_collections) + 2
            )
            raise fault
        return response

    with patch.object(httpx.Client, "post", interrupt_entity_upload):
        with pytest.raises(RuntimeError) as raised:
            with restore(artifact):
                raise AssertionError("An interrupted restore was admitted")
    assert raised.value is fault
    assert {
        item.name for item in client.get_collections().collections
    } == known_collections
    assert not list(restore_dir.iterdir())


def _verify_lazy_store(
    scratch: Path,
    source: Memory,
    workload: WorkloadBinding,
    restore_dir: Path,
    base_url: str,
    qdrant_port: int,
) -> None:
    """Keep the pinned Mem0 client's lazy state when reopening native storage."""
    reopened = connect_store(
        Path(source.db.db_path), base_url, qdrant_port, source.collection_name
    )
    with closing(reopened.vector_store.client), closing(reopened):
        assert reopened._entity_store is None
        artifact = capture_pair(
            reopened,
            scratch / "lazy-entity-baseline",
            workload,
            qdrant_port,
            base_url=base_url,
        )
        assert reopened._entity_store is None
    with restore_pair(
        artifact,
        workload,
        scratch=restore_dir,
        base_url=base_url,
        qdrant_port=qdrant_port,
    ) as restored:
        assert restored._entity_store is None
        assert _scores(restored) == _scores(source)


def verify_entity_snapshot(
    scratch: Path, base_url: str, qdrant_port: int
) -> dict[str, object]:
    """Check one real entity index and two isolated native copies.

    Use the snapshot suite's fixed embedding client. Replace the extraction
    response and entity classifier at their boundaries, while Mem0 owns
    persistence and ranking. Compare native IDs and full score details.
    """
    workload = WorkloadBinding(
        history_sha256=hashlib.sha256(
            f"{_LINKED}\n{_OTHER}".encode()
        ).hexdigest(),
        ingestion_policy="native-extraction-with-explicit-session",
        scope=_SCOPE,
        session_ids=(_SESSION, _OTHER_SESSION),
        embedding_source="fixture",
    )
    restore_dir = scratch / "entity-restores"
    restore_dir.mkdir()
    with (
        open_store(scratch / "entity-source.sqlite", base_url, qdrant_port) as (
            source,
            collection,
        ),
        closing(source),
        patch("mem0.memory.main.extract_entities", side_effect=_entities),
    ):
        ids = _seed(source)
        assert set(ids) == {_LINKED, _OTHER}
        client = source.vector_store.client
        entity_name = source.entity_store.collection_name
        assert entity_name == f"{collection}_entities"
        entities, next_page = client.scroll(entity_name, with_vectors=True)
        assert next_page is None
        (point,) = entities
        assert record(point.payload)["linked_memory_ids"] == [ids[_LINKED]]
        assert point.vector is not None

        baseline_scores = _scores(source)
        assert [row["id"] for row in baseline_scores] == [
            ids[_LINKED],
            ids[_OTHER],
        ]
        with patch("mem0.memory.main.extract_entities", return_value=[]):
            assert [row["id"] for row in _scores(source)] == [
                ids[_OTHER],
                ids[_LINKED],
            ]

        snapshots = client.list_snapshots(entity_name)
        artifact = capture_pair(
            source,
            scratch / "entity-baseline",
            workload,
            qdrant_port,
            base_url=base_url,
        )

        assert client.list_snapshots(entity_name) == snapshots
        _verify_restore_guards(
            artifact, workload, client, restore_dir, base_url, qdrant_port
        )
        before_copies = {
            item.name for item in client.get_collections().collections
        }
        restore = partial(
            restore_pair,
            artifact,
            workload,
            scratch=restore_dir,
            base_url=base_url,
            qdrant_port=qdrant_port,
        )
        with restore() as first, restore() as second:
            assert (
                len({collection, first.collection_name, second.collection_name})
                == 3
            )
            for store in (first, second):
                assert store._entity_store is not None
                copied, _ = client.scroll(
                    store.entity_store.collection_name, with_vectors=True
                )
                assert copied == entities
                assert _scores(store) == baseline_scores

            first.update(ids[_LINKED], text=_REVISED)
            assert client.count(first.entity_store.collection_name).count == 0
            assert client.count(second.entity_store.collection_name).count == 1
            assert _scores(second) == baseline_scores
            first_recall = search_hits(first, _SCOPE, _QUESTION)
            assert sorted(
                (text(item["id"]), text(item["memory"]))
                for item in first_recall
            ) == sorted([(ids[_LINKED], _REVISED), (ids[_OTHER], _OTHER)])

            second.update(ids[_OTHER], text="The spare badges moved upstairs.")
            assert search_hits(first, _SCOPE, _QUESTION) == first_recall
            assert _scores(source) == baseline_scores
            assert client.count(entity_name).count == 1

        assert {
            item.name for item in client.get_collections().collections
        } == before_copies
        assert not list(restore_dir.iterdir())
        entity_index = artifact.verified_manifest().get("entity_index")
        assert entity_index is not None
        _verify_lazy_store(
            scratch, source, workload, restore_dir, base_url, qdrant_port
        )
        _verify_scope_guards(
            source,
            point,
            workload,
            scratch / "unverified-entity-baseline",
            base_url,
            qdrant_port,
        )

    return {
        "entity_snapshot": entity_index["snapshot"],
        "native_entity_links_and_scores_preserved": True,
        "entity_ranking_counterfactual_verified": True,
        "entity_copy_writes_isolated": True,
        "entity_link_scope_verified": True,
        "entity_artifact_and_failed_upload_cleaned_up": True,
    }
