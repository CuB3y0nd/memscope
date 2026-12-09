"""Check that the adapter reports only qualified observation boundaries."""

from dataclasses import replace
from types import SimpleNamespace

from memscope import BackendProfile
from replay.memory.qualification import qualify_backend
from replay.memory.store import Memory


def test_requires_the_actual_adapter_version_and_configuration() -> None:
    """Keep unverified versions, clients, and settings out of the report."""
    profile = BackendProfile(
        "mem0",
        "2.2.1",
        {
            "vector_store": "qdrant",
            "vector_connection": "server",
            "history_store": "sqlite",
            "extraction_provider": "ollama",
            "embedding_provider": "ollama",
            "on_disk": "true",
            "qdrant_client": "1.20.0",
        },
        ("extract", "write", "recall", "delete"),
    )

    class SQLiteManager:
        """Represent the runtime history type without opening a database."""

    store = object.__new__(Memory)
    store.config = SimpleNamespace(
        vector_store=SimpleNamespace(provider="qdrant"),
        llm=SimpleNamespace(provider="ollama"),
        embedder=SimpleNamespace(provider="ollama"),
    )
    store.vector_store = SimpleNamespace(is_local=False, on_disk=True)
    store.db = SQLiteManager()
    assert qualify_backend(store, profile) == replace(
        profile, observations=("extract", "write", "recall")
    )
    assert qualify_backend(store, replace(profile, version="0.0.0")) is None
    assert qualify_backend(object(), profile) is None
    store.vector_store.is_local = True
    assert qualify_backend(store, profile) is None
