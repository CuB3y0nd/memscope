"""Run the pinned Mem0 backend and capture confirmed writes and recall order."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mem0 import Memory as Memory  # type: ignore[import-untyped]  # Mem0 2.2.1 has no py.typed marker.
from memscope import Collector, RecallHit

from benchmarks.inputs.schema import History, Message, source_datetime
from replay.memory.extraction import observe_extraction
from replay.memory.observation_time import historical_observation
from replay.memory.writes import observe_writes
from replay.profile import PROFILE

EXTRACTION_MODEL = PROFILE["extraction"]["tag"]
EMBEDDING_MODEL = PROFILE["embedding"]["tag"]


def connect_store(
    history: Path, ollama_url: str, qdrant_port: int, collection: str
) -> Memory:
    """Connect the pinned Mem0 model stack to local native storage.

    Args:
        history: SQLite history path for this Target.
        ollama_url: Origin serving the pinned extraction and embedding models.
        qdrant_port: Loopback Qdrant port.
        collection: Collection name with the pinned embedding dimension.

    Returns:
        Mem0 instance using the configured native stores and model profile.
        Backend initialization errors propagate to the launcher.
    """
    return Memory.from_config(
        {
            "vector_store": {
                "provider": "qdrant",
                "config": {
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
        The native store and its unique collection name. The collection is
        removed on exit. If the replay and cleanup both fail, cleanup is noted
        on the original exception. The launcher owns the SQLite file.
    """
    collection = f"replay_{uuid.uuid4().hex}"
    store = connect_store(history, ollama_url, qdrant_port, collection)
    try:
        yield store, collection
    except BaseException as error:
        try:
            store.vector_store.client.delete_collection(collection)
        except Exception:
            error.add_note(
                "The disposable Qdrant collection could not be removed."
            )
        raise
    else:
        store.vector_store.client.delete_collection(collection)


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


def ingest(
    store: Memory,
    collection: str,
    history: History,
    collector: Collector,
) -> tuple[dict[str, tuple[str, str]], int]:
    """Submit each allowed source session using one native inferred add.

    Args:
        store: Dedicated Mem0 instance for this execution.
        collection: Native vector collection scoped to the execution.
        history: Prepared history prefix in source session order.
        collector: Backend Adapter's evidence queue.

    Returns:
        A map from native IDs to the captured write event and exact text, and
        the count of results reported by native add calls.
    """
    writes: dict[str, tuple[str, str]] = {}
    added = 0
    for session in history.sessions:
        day = (
            source_datetime(session.original_time).date()
            if session.original_time
            else None
        )
        if day is None:
            print(
                "Session date unavailable. Native extraction uses the processing date."
            )
        with (
            historical_observation(store.llm, day),
            observe_add(
                store,
                collection,
                collector,
                writes,
                session.session_id,
            ),
        ):
            result = store.add(
                [_native_message(message) for message in session.messages],
                user_id=history.history_id,
                run_id=session.session_id,
                metadata={"history_id": history.history_id},
                infer=True,
            )
        added += len(result["results"])
    return writes, added


def _native_message(message: Message) -> dict[str, str]:
    """Preserve original roles or include the original LoCoMo speaker in text."""
    if message.original_role in ("user", "assistant"):
        return {"role": message.original_role, "content": message.content}
    if message.original_role is None and message.speaker is not None:
        return {
            "role": "user",
            "content": f"{message.speaker}: {message.content}",
        }
    raise ValueError("Unsupported textual turn for the Mem0 adapter")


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
