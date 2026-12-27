"""Open the application's pinned Mem0 backend and storage."""

import os
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from mem0 import Memory as Memory  # type: ignore[import-untyped]  # Mem0 2.2.1 has no py.typed marker.
from qdrant_client import QdrantClient

from benchmark_agent.memory.native_collections import disposable_collections
from benchmark_agent.profile import (
    ANSWER_TIMEOUT_SECONDS,
    EMBEDDING_TIMEOUT_SECONDS,
    LOCAL_MODEL_KEY,
    PROFILE,
    model_url,
)

EXTRACTION_MODEL = PROFILE["extraction"]["name"]
EMBEDDING_MODEL = PROFILE["embedding"]["name"]


def connect_store(
    history: Path,
    base_url: str,
    qdrant_port: int,
    collection: str,
    *,
    qdrant: QdrantClient | None = None,
) -> Memory:
    """Connect the pinned Mem0 model stack to local native storage.

    Args:
        history: SQLite history path for this Target.
        base_url: OpenAI API base serving the pinned extraction and embedding models.
        qdrant_port: Loopback Qdrant port.
        collection: Collection name with the pinned embedding dimension.
        qdrant: Optional existing client. Its owner closes it.

    Returns:
        Mem0 instance using the configured native stores and model profile.
        Backend initialization errors propagate to the launcher.
    """
    base_url = model_url(base_url)
    if os.environ.get("OPENROUTER_API_KEY"):
        raise ValueError(
            "Unset OPENROUTER_API_KEY for this local benchmark process"
        )
    store = Memory.from_config(
        {
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "client": qdrant,
                    "host": "127.0.0.1",
                    "port": qdrant_port,
                    "collection_name": collection,
                    "embedding_model_dims": PROFILE["embedding"]["dimensions"],
                    "on_disk": True,
                },
            },
            "llm": {
                "provider": "openai",
                "config": {
                    "model": EXTRACTION_MODEL,
                    "openai_base_url": base_url,
                    "api_key": LOCAL_MODEL_KEY,
                    "temperature": 0,
                    "max_tokens": PROFILE["extraction"]["max_tokens"],
                },
            },
            "embedder": {
                "provider": "openai",
                "config": {
                    "model": EMBEDDING_MODEL,
                    "openai_base_url": base_url,
                    "api_key": LOCAL_MODEL_KEY,
                    "embedding_dims": PROFILE["embedding"]["dimensions"],
                },
            },
            "history_db_path": str(history),
        }
    )
    # The native local provider may wait for a cold router load. A failed
    # request terminates this attempt instead of silently repeating it.
    store.llm.client.max_retries = 0
    store.llm.client.timeout = ANSWER_TIMEOUT_SECONDS
    store.embedding_model.client.max_retries = 0
    store.embedding_model.client.timeout = EMBEDDING_TIMEOUT_SECONDS
    return store


@contextmanager
def open_store(
    history: Path, base_url: str, qdrant_port: int
) -> Iterator[tuple[Memory, str]]:
    """Open a disposable Qdrant collection for the replay's SQLite history.

    Args:
        history: SQLite path owned by the replay launcher.
        base_url: Local model origin.
        qdrant_port: Loopback Qdrant port.

    Yields:
        The native store and its unique collection name. On exit, remove
        its Qdrant collections and close its clients. Preserve any original
        failure if collection cleanup fails. The launcher owns the SQLite file.
    """
    collection = f"replay_{uuid.uuid4().hex}"
    with (
        closing(
            QdrantClient(host="127.0.0.1", port=qdrant_port, trust_env=False)
        ) as qdrant,
        disposable_collections(qdrant, collection),
        closing(
            connect_store(
                history, base_url, qdrant_port, collection, qdrant=qdrant
            )
        ) as store,
    ):
        yield store, collection
