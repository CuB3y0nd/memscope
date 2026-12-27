"""Verify failure handling at the disposable native store boundary."""

from pathlib import Path
from typing import Never
from unittest.mock import Mock

import pytest
from benchmark_agent.memory.store import connect_store, open_store
from benchmark_agent.profile import (
    ANSWER_TIMEOUT_SECONDS,
    EMBEDDING_TIMEOUT_SECONDS,
)
from qdrant_client import QdrantClient
from qdrant_client.models import CollectionsResponse


def test_collections_cleanup_keeps_an_observed_interrupt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Leave the task interruption visible when disposable storage teardown fails."""
    interrupted = KeyboardInterrupt()
    client = Mock()
    client.collection_exists.side_effect = lambda name: (
        not name.endswith("_entities")
    )
    client.delete_collection.side_effect = OSError("cleanup failed")
    store = Mock()
    store.vector_store.client = client
    monkeypatch.setattr(
        "benchmark_agent.memory.store.QdrantClient", lambda **_: client
    )
    monkeypatch.setattr(
        "benchmark_agent.memory.store.connect_store", lambda *_, **__: store
    )

    with pytest.raises(KeyboardInterrupt) as caught:
        with open_store(
            tmp_path / "history.sqlite", "http://127.0.0.1:8080/v1", 6333
        ):
            raise interrupted
    assert caught.value is interrupted
    client.delete_collection.assert_called_once()


def test_disposes_collection_when_mem0_constructor_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Clean native state created before the pinned Mem0 SQLite constructor."""
    client = Mock(spec=QdrantClient)
    client.get_collections.return_value = CollectionsResponse(collections=[])
    client.delete_collection.return_value = True

    def exists(name: str) -> bool:
        """Model the collection created just before SQLite fails."""
        created = client.create_collection.call_args
        return created is not None and created.kwargs["collection_name"] == name

    error = OSError("controlled SQLite creation failure")

    def fail_sqlite(_: str) -> Never:
        """Check that native initialization has already created the collection."""
        client.create_collection.assert_called_once()
        raise error

    client.collection_exists.side_effect = exists
    monkeypatch.setattr(
        "benchmark_agent.memory.store.QdrantClient", lambda **_: client
    )
    monkeypatch.setattr("mem0.memory.main.EmbedderFactory.create", Mock())
    monkeypatch.setattr("mem0.memory.main.LlmFactory.create", Mock())
    monkeypatch.setattr("mem0.memory.main.SQLiteManager", fail_sqlite)
    with pytest.raises(OSError) as caught:
        with open_store(
            tmp_path / "history.sqlite", "http://127.0.0.1:8080/v1", 6333
        ):
            pytest.fail("A partial native store was exposed")

    assert caught.value is error
    client.delete_collection.assert_called_once_with(
        client.create_collection.call_args.kwargs["collection_name"]
    )
    client.close.assert_called_once()


def test_native_model_clients_share_the_cold_start_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Keep slow local extraction inside the same boundary as task inference."""
    store = Mock()
    monkeypatch.setattr(
        "benchmark_agent.memory.store.Memory.from_config", lambda _: store
    )

    connected = connect_store(
        tmp_path / "history.sqlite", "http://127.0.0.1:8080/v1", 6333, "replay"
    )

    assert connected is store
    assert store.llm.client.max_retries == 0
    assert store.llm.client.timeout == ANSWER_TIMEOUT_SECONDS
    assert store.embedding_model.client.max_retries == 0
    assert store.embedding_model.client.timeout == EMBEDDING_TIMEOUT_SECONDS
