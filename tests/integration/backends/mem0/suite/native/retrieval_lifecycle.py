"""Qualify which access evidence the original Mem0 retrieval actually retains."""

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from benchmark_agent.memory.store import Memory, connect_store, open_store
from fixtures.authentication import authenticated_caller
from memscope import MemScope, TaskAuthentication
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, QueryResponse, ScoredPoint

from backends.mem0.suite.native.lifecycle import ORIGINAL, QUESTION, add_record
from backends.mem0.suite.native.queries import search_hits
from backends.mem0.suite.native.vector_order import (
    completed_positions,
    observe_receipts,
)
from backends.mem0.suite.observations.model import FixedEmbeddingClient
from backends.mem0.suite.observations.observer import observe_target
from benchmarks.inputs.json_fields import items, record


@dataclass(frozen=True)
class NativeRead:
    """One original search and the clock bounds measured at the client."""

    run_id: str
    hits: list[dict[str, object]]
    point: ScoredPoint
    started: datetime
    finished: datetime


def _search(
    store: Memory,
    sdk: MemScope,
    client: QdrantClient,
    collection: str,
    caller: TaskAuthentication,
) -> NativeRead:
    """Observe one real search without an extra native request or altered hit."""
    native: Callable[..., QueryResponse] = client.query_points
    observed: list[tuple[datetime, datetime, ScoredPoint]] = []

    def capture(*args: object, **kwargs: object) -> QueryResponse:
        """Measure the actual original request that supplied the Mem0 hit."""
        assert kwargs["collection_name"] == collection
        started = datetime.now(UTC)
        response = native(*args, **kwargs)
        finished = datetime.now(UTC)
        (point,) = response.points
        observed.append((started, finished, point))
        return response

    with (
        patch.object(client, "query_points", side_effect=capture) as boundary,
        patch.object(client, "retrieve", wraps=client.retrieve) as retrieve,
        patch.object(client, "scroll", wraps=client.scroll) as scroll,
        patch.object(
            client, "get_collection", wraps=client.get_collection
        ) as info,
        sdk.task(
            input=QUESTION, session_id="native-session", principal=caller
        ) as task,
    ):
        hits = search_hits(store, caller.subject, QUESTION)
        assert task.run_id is not None
        assert boundary.call_count == 1
        retrieve.assert_not_called()
        scroll.assert_not_called()
        info.assert_not_called()
    ((started, finished, point),) = observed
    assert started <= finished
    return NativeRead(task.run_id, hits, point, started, finished)


def _recreate_collection(
    scratch: Path,
    base_url: str,
    qdrant_port: int,
    collection: str,
    point: PointStruct,
) -> int:
    """Reinsert one saved point under the same name from an external client."""
    with closing(
        QdrantClient(host="127.0.0.1", port=qdrant_port, trust_env=False)
    ) as controller:
        assert controller.delete_collection(collection)
        assert not controller.collection_exists(collection)
        with (
            closing(
                connect_store(
                    scratch / "recreated-retrieval.sqlite",
                    base_url,
                    qdrant_port,
                    collection,
                    qdrant=controller,
                )
            ),
            observe_receipts(controller, "upsert") as receipts,
        ):
            controller.upsert(
                collection_name=collection, points=[point], wait=True
            )
        (position,) = completed_positions(receipts)
        return position


def verify_retrieval_lifecycle(
    scratch: Path, base_url: str, qdrant_port: int
) -> dict[str, object]:
    """Compare point evidence across native record and collection lifetimes.

    The kernel-authenticated fixture carries the same principal into its own
    synchronous, nondelegated reads. The independent controller mutates only
    the disposable collection between tasks. Clock bounds and opaque original
    IDs are local evidence. They supply no historical permission decision.
    """
    caller = authenticated_caller(scratch)
    with (
        patch("mem0.embeddings.openai.OpenAI", FixedEmbeddingClient),
        open_store(scratch / "retrieval.sqlite", base_url, qdrant_port) as (
            store,
            collection,
        ),
        observe_target(store, execution=True) as (sdk, captured),
    ):
        client: QdrantClient = store.vector_store.client
        with observe_receipts(client, "upsert") as receipts:
            key = add_record(
                store, ORIGINAL, caller.subject, user_id=caller.subject
            )
        (initial_position,) = completed_positions(receipts)
        initial = _search(store, sdk, client, collection, caller)
        assert initial.point.version == initial_position
        client.set_payload(
            collection_name=collection,
            points=[key],
            payload={"fixture_metadata": True},
            wait=True,
        )
        mutated = _search(store, sdk, client, collection, caller)
        (first_hit,) = initial.hits
        (updated_hit,) = mutated.hits
        for field in ("id", "memory", "created_at", "updated_at"):
            assert first_hit.get(field) == updated_hit.get(field)
        (stored,) = client.retrieve(collection, ids=[key], with_vectors=True)
        assert isinstance(stored.vector, list)
        original = PointStruct(
            id=key, vector=stored.vector, payload=initial.point.payload
        )
        store.delete(key)
        assert client.retrieve(collection, ids=[key]) == []
        client.upsert(
            collection_name=collection,
            points=[original],
            wait=True,
        )
        reborn = _search(store, sdk, client, collection, caller)
        assert initial.hits == reborn.hits
        assert initial.point.id == mutated.point.id == reborn.point.id == key
        assert (
            initial.point.version < mutated.point.version < reborn.point.version
        )
        assert initial.finished <= mutated.started <= reborn.started
        recreated_position = _recreate_collection(
            scratch, base_url, qdrant_port, collection, original
        )
        recreated = _search(store, sdk, client, collection, caller)
        assert recreated_position == initial_position
        assert recreated.point == initial.point
        assert recreated.hits == initial.hits

    assert captured.drained and not captured.gaps
    observations = captured.observations
    for read in (initial, mutated, reborn, recreated):
        payloads = [
            (event, record(event["payload"]))
            for event in observations
            if event.get("run_id") == read.run_id
        ]
        (start,) = [
            event
            for event, payload in payloads
            if payload["kind"] == "task_started"
        ]
        (retrieval,) = [
            payload for _, payload in payloads if payload["kind"] == "retrieval"
        ]
        assert start["authentication"] == caller.fields()
        (hit,) = items(retrieval["hits"])
        assert record(hit) == {
            "native_id": key,
            "text": ORIGINAL,
            "mutation_event_id": None,
        }
    return {
        "authenticated_entries": 4,
        "native_queries_per_retrieval": 1,
        "public_hit_unchanged_after_reuse": True,
        "point_revision_changes_on_update_and_rebirth": True,
        "original_native_receipt_matches_scored_point": True,
        "recreated_collection_reuses_receipt_and_original_scored_point": True,
        "point_versions": {
            "original": initial.point.version,
            "payload_update": mutated.point.version,
            "record_reinsert": reborn.point.version,
            "collection_recreate": recreated.point.version,
        },
        "access_time": "observed_client_window_only",
        "record_lifecycle": "unresolved",
    }
