"""Replay a pinned multi-session benchmark case and record its Journal evidence."""

import argparse
import json
import os
import sqlite3
import uuid
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from replay.collector import Collector, http_delivery
from replay.memory import EMBEDDING_MODEL, EXTRACTION_MODEL, ingest, open_store, recall
from replay.model import answer_question
from replay.profile import PROFILE

from benchmarks.inputs import History, TaskInput, read_workload


def run(
    collector: Collector, database: Path, task: TaskInput, history: History
) -> dict[str, object]:
    """Run the native extraction, recall, and model request once."""
    ollama = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    session_id = f"question-{uuid.uuid4().hex}"
    run_id = str(uuid.uuid4())
    with open_store(database, ollama, int(os.environ.get("QDRANT_PORT", "6333"))) as (
        store,
        collection,
    ):
        writes, added = ingest(store, collection, history, collector)
        hits = recall(store, history.history_id, task.question, writes)
        retrieval = collector.offer(
            {"kind": "retrieval", "query": task.question, "hits": hits}, session_id
        )
        selected = hits[0] if hits else None
        slot = (
            {"event_id": retrieval, "position": 0, "native_id": selected["native_id"]}
            if retrieval is not None and selected is not None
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
                session_id,
            )

        reply = answer_question(
            ollama,
            task.question,
            selected["text"] if selected else None,
            on_context=capture_context,
        )
        output = reply.output.model_dump()
        collector.offer(
            {
                "kind": "task_result",
                "run_id": run_id,
                "model": reply.model,
                "output": output,
            },
            session_id,
        )
    print(
        f"Task {task.task_id}: {len(history.sessions)} history sessions, {added} native results, "
        f"{len(hits)} recall hits."
    )
    print(f"Recorded task {run_id}.")
    return {
        "task_id": task.task_id,
        "history_id": history.history_id,
        "run_id": run_id,
        "session_id": session_id,
        "source_id": os.environ.get("MEMSCOPE_SOURCE_ID", "local"),
        "retrieval_event_id": retrieval,
        "runtime": {
            "mem0ai": version("mem0ai"),
            "qdrant_client": version("qdrant-client"),
            "sqlite": sqlite3.sqlite_version,
            "extraction_model": EXTRACTION_MODEL,
            "embedding_model": EMBEDDING_MODEL,
            "answer_model": reply.model,
            "profile": PROFILE,
        },
        "context_use": {
            "text": reply.fragment,
            "recall_position": 0,
            "native_id": selected["native_id"],
        }
        if reply.fragment is not None and selected
        else None,
        "output": output,
    }


def main() -> None:
    """Read the prepared workload and flush capture after its task finishes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="Prepared input for one task.")
    parser.add_argument(
        "--trace-output", type=Path, help="Save the local observation trace."
    )
    args = parser.parse_args()
    history, task = read_workload(args.target)

    destination = os.environ.get("MEMSCOPE_URL", "http://127.0.0.1:5700")
    collector = Collector(
        http_delivery(destination, os.environ["MEMSCOPE_INGEST_TOKEN"])
    )
    try:
        with TemporaryDirectory(prefix="memscope-replay-") as directory:
            trace = run(collector, Path(directory) / "history.sqlite", task, history)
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
        print(f"Trace saved to {args.trace_output}")
    if not delivered:
        raise SystemExit(
            "The task ran, but some Journal evidence could not be delivered."
        )


if __name__ == "__main__":
    main()
