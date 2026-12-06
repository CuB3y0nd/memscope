"""Run the pinned Mem0 backend and capture confirmed writes and recall order."""

import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import TypedDict

from mem0 import Memory as Memory  # type: ignore[import-untyped]  # Mem0 2.2.1 has no py.typed marker.
from qdrant_client.models import PointStruct, UpdateResult

from benchmarks.inputs import History, Message

from .collector import Collector
from .profile import PROFILE

EXTRACTION_MODEL = PROFILE["extraction"]["tag"]
EMBEDDING_MODEL = PROFILE["embedding"]["tag"]


class RecallHit(TypedDict):
    """One ordered native recall slot and its observed write, when known."""

    native_id: str
    text: str
    mutation_event_id: str | None


def connect_store(
    history: Path, ollama_url: str, qdrant_port: int, collection: str
) -> Memory:
    """Connect Mem0 to a named collection and its SQLite history."""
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
    """Open a fresh SQLite history and a dedicated Qdrant collection."""
    collection = f"replay_{uuid.uuid4().hex}"
    store = connect_store(history, ollama_url, qdrant_port, collection)
    try:
        yield store, collection
    finally:
        store.vector_store.client.delete_collection(collection)


def ingest(
    store: Memory,
    collection: str,
    history: History,
    collector: Collector,
) -> tuple[dict[str, tuple[str, str]], int]:
    """Forward each source session and correlate its confirmed native writes."""
    backend = store.vector_store.client
    native_upsert = backend.upsert
    writes: dict[str, tuple[str, str]] = {}
    session_id: str | None = None

    def observe_upsert(
        collection_name: str, points: Sequence[PointStruct], **kwargs: object
    ) -> UpdateResult:
        receipt: UpdateResult = native_upsert(collection_name, points, **kwargs)
        if (
            collection_name == collection
            and kwargs.get("wait", True)
            and receipt.status.value == "completed"
        ):
            for point in points:
                native_id = str(point.id)
                writes.pop(native_id, None)
                body = (point.payload or {}).get("data")
                if isinstance(body, str):
                    event_id = collector.offer(
                        {"kind": "mutation", "native_id": native_id, "text": body},
                        session_id,
                    )
                    if event_id is not None:
                        writes[native_id] = (event_id, body)
        return receipt

    backend.upsert = observe_upsert
    try:
        added = 0
        for session in history.sessions:
            session_id = session.session_id
            result = store.add(
                [_native_message(message) for message in session.messages],
                user_id=history.history_id,
                run_id=session_id,
                metadata={"history_id": history.history_id},
                infer=True,
            )
            added += len(result["results"])
        return writes, added
    finally:
        backend.upsert = native_upsert


def _native_message(message: Message) -> dict[str, str]:
    if message.original_role in ("user", "assistant"):
        return {"role": message.original_role, "content": message.content}
    if message.original_role is None and message.speaker is not None:
        return {"role": "user", "content": f"{message.speaker}: {message.content}"}
    raise ValueError("Unsupported textual turn for the Mem0 adapter")


def recall(
    store: Memory, history_id: str, question: str, writes: dict[str, tuple[str, str]]
) -> list[RecallHit]:
    """Run native recall once and keep the original slot order."""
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
                "mutation_event_id": write[0] if write and write[1] == text else None,
            }
        )
    return hits
