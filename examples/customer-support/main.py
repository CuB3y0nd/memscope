"""Write and later recall a fictional support memory through real Mem0."""

import os
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

from collector import Collector, http_delivery
from mem0 import Memory


def run(collector: Collector, history: Path) -> None:
    """Run the existing native operations once and report their observed evidence."""
    ollama = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    collection = f"support_{uuid.uuid4().hex}"
    memory = Memory.from_config(
        {
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "host": "127.0.0.1",
                    "port": int(os.environ.get("QDRANT_PORT", "6333")),
                    "collection_name": collection,
                    "embedding_model_dims": 384,
                    "on_disk": True,
                },
            },
            "llm": {
                "provider": "ollama",
                "config": {
                    "model": "gemma4:e4b-it-qat",
                    "ollama_base_url": ollama,
                    "temperature": 0,
                    "max_tokens": 1024,
                },
            },
            "embedder": {
                "provider": "ollama",
                "config": {
                    "model": "all-minilm:22m",
                    "ollama_base_url": ollama,
                    "embedding_dims": 384,
                },
            },
            "history_db_path": str(history),
        }
    )
    backend = memory.vector_store.client
    native_upsert = backend.upsert
    versions: dict[str, tuple[str, str]] = {}
    onboarding = f"onboarding-{uuid.uuid4().hex}"
    support = f"support-{uuid.uuid4().hex}"

    def observe_upsert(collection_name, points, **kwargs):
        receipt = native_upsert(collection_name, points, **kwargs)
        if (
            collection_name == collection
            and kwargs.get("wait", True)
            and receipt.status.value == "completed"
        ):
            for point in points:
                body = (point.payload or {}).get("data")
                if isinstance(body, str):
                    identity = collector.offer(
                        {
                            "kind": "mutation",
                            "native_id": str(point.id),
                            "text": body,
                        },
                        onboarding,
                    )
                    if identity is not None:
                        versions[str(point.id)] = (identity, body)
        return receipt

    backend.upsert = observe_upsert
    try:
        result = memory.add(
            [
                {
                    "role": "user",
                    "content": "Cedar account Maple uses the Basic support plan for Atlas effective 2027-01-11.",
                }
            ],
            user_id="cedar-maple",
            run_id=onboarding,
            metadata={"tenant_id": "cedar"},
            infer=True,
        )
        query = "Which support plan covers Atlas for Cedar account Maple?"
        returned = memory.search(
            query, filters={"user_id": "cedar-maple", "tenant_id": "cedar"}, top_k=3
        )
        hits = []
        for hit in returned["results"]:
            native_id, text = hit["id"], hit["memory"]
            observed = versions.get(native_id)
            hits.append(
                {
                    "native_id": native_id,
                    "text": text,
                    "mutation_event_id": observed[0]
                    if observed and observed[1] == text
                    else None,
                }
            )
        collector.offer({"kind": "retrieval", "query": query, "hits": hits}, support)
        print(
            f"Mem0 wrote {len(result['results'])} record(s) and returned {len(hits)} hit(s)."
        )
        if not result["results"] or not any("Basic" in hit["text"] for hit in hits):
            raise RuntimeError(
                "The Reference Target did not observe the expected synthetic memory"
            )
    finally:
        backend.upsert = native_upsert
        backend.delete_collection(collection)


def main() -> None:
    """Run the synthetic task and flush observations only after it finishes."""
    destination = os.environ.get("MEMSCOPE_URL", "http://127.0.0.1:5700")
    collector = Collector(
        http_delivery(destination, os.environ["MEMSCOPE_INGEST_TOKEN"])
    )
    try:
        with TemporaryDirectory(prefix="memscope-support-") as tmp:
            run(collector, Path(tmp) / "history.sqlite")
    finally:
        delivered = collector.close()
    if not delivered:
        raise SystemExit(
            "The task ran, but some Journal evidence could not be delivered."
        )


if __name__ == "__main__":
    main()
