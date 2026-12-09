"""Run the pinned Mem0 backend and capture confirmed writes and recall order."""

import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from mem0 import Memory as Memory  # type: ignore[import-untyped]  # Mem0 2.2.1 has no py.typed marker.
from memscope import Collector, RecallHit
from qdrant_client import QdrantClient

from replay.memory.extraction import observe_extraction
from replay.memory.native_collections import disposable_collections
from replay.memory.writes import observe_writes
from replay.profile import PROFILE

EXTRACTION_MODEL = PROFILE["extraction"]["tag"]
EMBEDDING_MODEL = PROFILE["embedding"]["tag"]


def connect_store(
    history: Path,
    ollama_url: str,
    qdrant_port: int,
    collection: str,
    *,
    qdrant: QdrantClient | None = None,
) -> Memory:
    """Connect the pinned Mem0 model stack to local native storage.

    Args:
        history: SQLite history path for this Target.
        ollama_url: Origin serving the pinned extraction and embedding models.
        qdrant_port: Loopback Qdrant port.
        collection: Collection name with the pinned embedding dimension.
        qdrant: Optional existing client. Its owner closes it.

    Returns:
        Mem0 instance using the configured native stores and model profile.
        Backend initialization errors propagate to the launcher.
    """
    return Memory.from_config(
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
                "provider": "ollama",
                "config": {
                    "model": EXTRACTION_MODEL,
                    "ollama_base_url": ollama_url,
                    "temperature": 0,
                    "max_tokens": PROFILE["extraction"]["max_tokens"],
                },
            },
            "embedder": {
                "provider": "ollama",
                "config": {
                    "model": EMBEDDING_MODEL,
                    "ollama_base_url": ollama_url,
                    "embedding_dims": PROFILE["embedding"]["dimensions"],
                },
            },
            "history_db_path": str(history),
        }
    )


@contextmanager
def open_store(
    history: Path, ollama_url: str, qdrant_port: int
) -> Iterator[tuple[Memory, str]]:
    """Open a disposable Qdrant collection for the replay's SQLite history.

    Args:
        history: SQLite path owned by the replay launcher.
        ollama_url: Local model origin.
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
                history, ollama_url, qdrant_port, collection, qdrant=qdrant
            )
        ) as store,
    ):
        yield store, collection


@contextmanager
def observe_add(
    store: Memory,
    collection: str,
    collector: Collector,
    writes: dict[str, tuple[str, str]],
    session_id: str,
) -> Iterator[None]:
    """Bind extraction and committed writes from one Mem0 add.

    Args:
        store: Dedicated Mem0 instance for the replay.
        collection: Collection within which write receipts are observed.
        collector: Queue for the registered Backend Adapter.
        writes: Mutable index of captured write IDs and their exact text.
        session_id: Source session that supplies the native add.

    Yields:
        Control to the original add call. The hooks share an operation UUID
        and restore the native clients when the scope exits.
    """
    operation_id = str(uuid.uuid4())
    with (
        observe_extraction(
            store.llm.client, collector, session_id, operation_id
        ),
        observe_writes(
            store.vector_store.client,
            collection,
            collector,
            writes,
            session_id,
            operation_id=operation_id,
        ),
    ):
        yield


def recall(
    store: Memory,
    history_id: str,
    question: str,
    writes: dict[str, tuple[str, str]],
) -> list[RecallHit]:
    """Run one scoped search and preserve the order of its returned slots.

    Args:
        store: Native Mem0 instance.
        history_id: Identity applied to both retrieval filters.
        question: Original question passed to search.
        writes: Captured write IDs and texts indexed by native record.

    Returns:
        The ordered results from the native call. A hit points to a recorded
        write only when its exact text matches that write's captured content.
    """
    returned = store.search(
        question,
        filters={"user_id": history_id, "history_id": history_id},
        top_k=3,
    )
    hits: list[RecallHit] = []
    for hit in returned["results"]:
        native_id, text = hit["id"], hit["memory"]
        write = writes.get(native_id)
        hits.append(
            {
                "native_id": native_id,
                "text": text,
                "mutation_event_id": write[0]
                if write and write[1] == text
                else None,
            }
        )
    return hits
