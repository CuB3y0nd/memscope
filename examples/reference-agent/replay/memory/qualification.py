"""Match the actual Mem0 adapter to the deployment's approved profile."""

from dataclasses import replace
from importlib.metadata import version

from memscope import BackendProfile

from replay.memory.store import Memory


def qualify_backend(
    store: Memory, expected: BackendProfile | None
) -> BackendProfile | None:
    """Report qualified observation boundaries when the local settings match.

    Args:
        store: The existing memory client selected for observation.
        expected: The deployment's approved profile, when available.

    Returns:
        The matching profile or None. The check uses loaded package metadata
        and materialized configuration. It performs no native operations and
        leaves the coverage of individual observations to the Journal.
    """
    if (
        expected is None
        or expected.adapter != "mem0"
        or expected.version != version("mem0ai")
        or type(store) is not Memory
        or store.config.vector_store.provider != "qdrant"
    ):
        return None
    config = store.config
    vector_store = config.vector_store
    configuration = {
        "vector_store": vector_store.provider,
        "vector_connection": "local"
        if store.vector_store.is_local
        else "server",
        "history_store": "sqlite"
        if type(store.db).__name__ == "SQLiteManager"
        else "unknown",
        "extraction_provider": config.llm.provider,
        "embedding_provider": config.embedder.provider,
        "on_disk": "true" if store.vector_store.on_disk else "false",
        "qdrant_client": version("qdrant-client"),
    }
    observations = tuple(
        operation
        for operation in expected.observations
        if operation in ("extract", "write", "recall")
    )
    if configuration != expected.configuration or not observations:
        return None
    return replace(expected, observations=observations)
