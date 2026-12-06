"""Write and later recall a fictional support memory through real Mem0."""

import argparse
import json
import os
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict

from collector import Collector, http_delivery
from decision import MODEL, decide_support
from mem0 import Memory


class RecallHit(TypedDict):
    """One slot in the native recall order, with the exact observed write if known."""

    native_id: str
    text: str
    mutation_event_id: str | None


def run(collector: Collector, history: Path) -> dict[str, object]:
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
                    "model": MODEL,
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
    run_id = str(uuid.uuid4())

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
        query = "Is priority support included for Maple's Atlas product?"
        returned = memory.search(
            query, filters={"user_id": "cedar-maple", "tenant_id": "cedar"}, top_k=3
        )
        hits: list[RecallHit] = []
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
        retrieval = collector.offer(
            {"kind": "retrieval", "query": query, "hits": hits}, support
        )
        print(
            f"Mem0 wrote {len(result['results'])} record(s) and returned {len(hits)} hit(s)."
        )
        if not result["results"] or not any("Basic" in hit["text"] for hit in hits):
            raise RuntimeError(
                "The Reference Target did not observe the expected synthetic memory"
            )
        selected = hits[0]
        slot = (
            {"event_id": retrieval, "position": 0, "native_id": selected["native_id"]}
            if retrieval is not None
            else None
        )

        def capture_context(fragment: str | None) -> None:
            collector.offer(
                {
                    "kind": "context_use",
                    "run_id": run_id,
                    "fragment": fragment,
                    "retrieval": slot if fragment is not None else None,
                },
                support,
                schema_version=2,
            )

        trace = decide_support(ollama, selected["text"], on_context=capture_context)
        decision = trace.decision.model_dump()
        collector.offer(
            {
                "kind": "task_result",
                "run_id": run_id,
                "model": trace.model,
                "decision": decision,
            },
            support,
            schema_version=2,
        )
        print(f"Support run {run_id} returned {trace.decision.reason}.")
        return {
            "run_id": run_id,
            "session_id": support,
            "source_id": "support-demo",
            "retrieval_event_id": retrieval,
            "model": trace.model,
            "context_use": {
                "text": trace.fragment,
                "recall_position": 0,
                "native_id": selected["native_id"],
                "version_id": selected["mutation_event_id"],
            }
            if trace.fragment is not None
            else None,
            "decision": decision,
        }
    finally:
        backend.upsert = native_upsert
        backend.delete_collection(collection)


def main() -> None:
    """Run the synthetic task and flush observations only after it finishes."""
    destination = os.environ.get("MEMSCOPE_URL", "http://127.0.0.1:5700")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trace-output", type=Path, help="Write a local support decision trace."
    )
    args = parser.parse_args()
    collector = Collector(
        http_delivery(destination, os.environ["MEMSCOPE_INGEST_TOKEN"])
    )
    try:
        with TemporaryDirectory(prefix="memscope-support-") as tmp:
            trace = run(collector, Path(tmp) / "history.sqlite")
    finally:
        delivered = collector.close()
    if args.trace_output is not None:
        trace["journal_delivery_confirmed"] = delivered
        descriptor = os.open(
            args.trace_output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(trace, output, indent=2)
            output.write("\n")
        print(f"Support decision trace written to {args.trace_output}")
    if not delivered:
        raise SystemExit(
            "The task ran, but some Journal evidence could not be delivered."
        )


if __name__ == "__main__":
    main()
