"""Qualify native Mem0 reset against disposable Qdrant and SQLite stores."""

from pathlib import Path
from unittest.mock import patch

from benchmark_agent.memory.store import Memory, connect_store, open_store

from backends.mem0.suite.native import lifecycle
from backends.mem0.suite.native.queries import search_hits

QUESTION = lifecycle.QUESTION
SCOPES = (lifecycle.HISTORY, lifecycle.OTHER_HISTORY)
MESSAGES = [{"role": "user", "content": "Retain this turn until reset."}]


def _seed(store: Memory, scope: str) -> str:
    native_id = lifecycle.add_record(
        store, lifecycle.ORIGINAL, scope, user_id=scope
    )
    store.db.save_messages(MESSAGES, scope)
    assert lifecycle.history_events(store, native_id) == ["ADD"]
    assert len(store.db.get_last_messages(scope)) == 1
    assert [hit["id"] for hit in search_hits(store, scope, QUESTION)] == [
        native_id
    ]
    return native_id


def _expect_cleared(store: Memory, identities: dict[str, str]) -> None:
    for scope, native_id in identities.items():
        assert store.vector_store.get(native_id) is None
        assert lifecycle.history_events(store, native_id) == []
        assert store.db.get_last_messages(scope) == []
        assert search_hits(store, scope, QUESTION) == []


def _observe_partial_reset(
    scratch: Path, base_url: str, qdrant_port: int
) -> None:
    # Fail the actual collection deletion after Mem0 has reset its SQLite data.
    history = scratch / "partial-reset.sqlite"
    with open_store(history, base_url, qdrant_port) as (store, _):
        scope = lifecycle.HISTORY
        native_id = _seed(store, scope)
        failure = OSError("Controlled collection reset failure")
        with patch.object(
            store.vector_store.client, "delete_collection", side_effect=failure
        ):
            try:
                store.reset()
            except OSError as error:
                assert error is failure
            else:
                raise AssertionError(
                    "Mem0 did not surface the collection reset failure"
                )
        assert store.vector_store.get(native_id) is not None
        assert lifecycle.history_events(store, native_id) == []
        assert store.db.get_last_messages(scope) == []


def verify_reset(
    scratch: Path, base_url: str, qdrant_port: int
) -> dict[str, object]:
    """Measure successful reset, isolation, reuse, and partial failure.

    Args:
        scratch: Private directory for the disposable SQLite histories.
        base_url: Verified local llama.cpp endpoint for embeddings.
        qdrant_port: Loopback port of the suite's disposable Qdrant service.

    Returns:
        Measured outcomes for the backing stores and subsequent native recall.
    """
    history = scratch / "reset.sqlite"
    control_history = scratch / "reset-control.sqlite"
    with (
        open_store(history, base_url, qdrant_port) as (store, collection),
        open_store(control_history, base_url, qdrant_port) as (control, _),
    ):
        identities = {scope: _seed(store, scope) for scope in SCOPES}
        control_id = _seed(control, lifecycle.HISTORY)
        store.reset()
        _expect_cleared(store, identities)

        reopened = connect_store(history, base_url, qdrant_port, collection)
        try:
            _expect_cleared(reopened, identities)
            fresh_id = _seed(reopened, lifecycle.HISTORY)
            assert fresh_id not in identities.values()
            assert (
                search_hits(reopened, lifecycle.OTHER_HISTORY, QUESTION) == []
            )
        finally:
            reopened.close()

        assert control.vector_store.get(control_id) is not None
        assert lifecycle.history_events(control, control_id) == ["ADD"]
        assert len(control.db.get_last_messages(lifecycle.HISTORY)) == 1
        assert [
            hit["id"]
            for hit in search_hits(control, lifecycle.HISTORY, QUESTION)
        ] == [control_id]

    _observe_partial_reset(scratch, base_url, qdrant_port)
    return {
        "cleared_history_scopes": len(identities),
        "old_points_absent": True,
        "native_history_cleared": True,
        "recent_messages_cleared": True,
        "empty_recall_after_reopen": True,
        "new_memory_recalled": True,
        "separate_instance_retained": True,
        "partial_failure": {
            "native_error_preserved": True,
            "sqlite_cleared": True,
            "qdrant_point_retained": True,
        },
    }
