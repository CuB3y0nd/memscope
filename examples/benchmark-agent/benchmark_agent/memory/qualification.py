"""Check the native backend against the frozen reference profile."""

import json
from dataclasses import dataclass, replace
from importlib.metadata import version
from pathlib import Path

from benchmark_agent.memory.store import Memory


@dataclass(frozen=True)
class BackendProfile:
    """Observation capabilities of this actual reference backend configuration."""

    adapter: str
    version: str
    configuration: dict[str, str]
    observations: tuple[str, ...]


def reference_profile() -> BackendProfile:
    """Load the immutable expected profile distributed with the application."""
    file = Path(__file__).resolve().parents[2] / "memory-profile.json"
    profile = json.loads(file.read_text(encoding="utf-8"))
    return BackendProfile(
        adapter=profile["adapter"],
        version=profile["version"],
        configuration=profile["configuration"],
        observations=tuple(profile["observations"]),
    )


def qualify_backend(
    store: Memory, expected: BackendProfile
) -> BackendProfile | None:
    """Report qualified observation boundaries when actual settings match.

    Uses installed package metadata and existing native configuration.
    Evidence available during an operation depends on its actual capture.
    """
    if (
        expected.adapter != "mem0"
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
