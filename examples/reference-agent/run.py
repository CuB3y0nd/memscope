"""Replay a pinned multi-session benchmark case and record its Journal evidence."""

import argparse
import json
import os
import sqlite3
import uuid
from contextlib import suppress
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from memscope import (
    CaptureConfig,
    Collector,
    RecallSlot,
    TaskAuthentication,
    TaskCapture,
)
from replay.ingestion import ingest
from replay.memory.qualification import qualify_backend
from replay.memory.store import (
    EMBEDDING_MODEL,
    EXTRACTION_MODEL,
    open_store,
    recall,
)
from replay.model.answer import answer_question
from replay.profile import PROFILE

from benchmarks.inputs.prepared import read_workload
from benchmarks.inputs.schema import History, TaskInput, source_datetime


def run(
    backend: Collector,
    execution: Collector,
    database: Path,
    task: TaskInput,
    history: History,
    *,
    capture_config: CaptureConfig,
    worker: Path | None = None,
    authentication: TaskAuthentication | None = None,
) -> dict[str, object]:
    """Replay one prepared workload and emit observations from its actual calls.

    Args:
        backend: Collector using the registered Backend Adapter credential.
        execution: Collector using the registered Execution Hook credential.
        database: Disposable SQLite history file for the run.
        task: Authorized question from the prepared input.
        history: Session prefix paired with the question.
        capture_config: Source registrations and the deployment's approved profile.
        worker: Private Worker socket when isolated tools are enabled.
        authentication: Credential-free evidence from an authenticated task
            entry. A prepared file by itself supplies no caller identity.

    Returns:
        A local trace with the captured request, observations, and journal
        references. It contains the model's answer and its captured context.

    The application records failure or cancellation before propagating the
    original error. Its caller drains the observation queues at shutdown.
    """
    ollama = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    session_id = f"question-{uuid.uuid4().hex}"
    backend_source = capture_config.backend.id
    execution_source = capture_config.execution.id
    capture = TaskCapture(execution, session_id)
    with suppress(Exception):
        capture.record_start(task.question, authentication=authentication)
    try:
        question_date = (
            source_datetime(task.original_time).date()
            if task.original_time
            else None
        )
        with open_store(
            database, ollama, int(os.environ.get("QDRANT_PORT", "6333"))
        ) as (
            store,
            collection,
        ):
            qualified_backend = qualify_backend(
                store, capture_config.backend_profile
            )
            writes, added = ingest(store, collection, history, backend)
            hits = recall(store, history.history_id, task.question, writes)
            retrieval = backend.record_recall(
                task.question,
                hits,
                session_id=session_id,
                run_id=capture.run_id,
            )
            selected = hits[0] if hits else None
            slot: RecallSlot | None = (
                {
                    "source_id": backend_source,
                    "event_id": retrieval,
                    "position": 0,
                    "native_id": selected["native_id"],
                }
                if retrieval is not None and selected is not None
                else None
            )

            def capture_context(fragment: str | None) -> str | None:
                """Claim the original slot only when its text was submitted."""
                return capture.record_context(
                    fragment,
                    origin=slot
                    if selected is not None and fragment == selected["text"]
                    else None,
                )

            reply = answer_question(
                ollama,
                task.question,
                selected["text"] if selected else None,
                on_context=capture_context,
                question_date=question_date,
                worker=worker,
            )
            output = reply.output.model_dump()
    except KeyboardInterrupt:
        with suppress(Exception):
            capture.record_result("cancelled")
        raise
    except Exception:
        with suppress(Exception):
            capture.record_result("failed")
        raise
    with suppress(Exception):
        capture.record_result("completed", model=reply.model, output=output)
    print(
        f"Task {task.task_id}: {len(history.sessions)} history sessions, {added} native results, "
        f"{len(hits)} recall hits."
    )
    print(f"Recorded task {capture.run_id}.")
    return {
        "task_id": task.task_id,
        "history_id": history.history_id,
        "run_id": capture.run_id,
        "session_id": session_id,
        "backend_source_id": backend_source,
        "execution_source_id": execution_source,
        "backend_profile": asdict(qualified_backend)
        if qualified_backend
        else None,
        "retrieval_event_id": retrieval,
        "question_date": question_date.isoformat() if question_date else None,
        "runtime": {
            "mem0ai": version("mem0ai"),
            "qdrant_client": version("qdrant-client"),
            "sqlite": sqlite3.sqlite_version,
            "extraction_model": EXTRACTION_MODEL,
            "embedding_model": EMBEDDING_MODEL,
            "answer_model": reply.model,
            "langchain": version("langchain"),
            "langchain_ollama": version("langchain-ollama"),
            "mode": "tools" if worker is not None else "direct",
            "observation_date_policy": "source_session_date_if_available",
            "profile": PROFILE,
        },
        "context_use": {
            "text": reply.fragment,
            "recall_position": 0,
            "native_id": selected["native_id"],
        }
        if selected is not None and reply.fragment == selected["text"]
        else None,
        "model_requests": reply.requests,
        "tool_results": reply.tool_results,
        "output": output,
    }


def main() -> None:
    """Load one prepared task and run it with separate source credentials.

    Drain both collectors on normal exit, failure, or cancellation. When a
    trace path is supplied, write a new owner-only file after the run.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "target", type=Path, help="Prepared input for one task."
    )
    parser.add_argument(
        "--trace-output", type=Path, help="Save the local observation trace."
    )
    parser.add_argument(
        "--worker", type=Path, help="Enable Bash through this Worker socket."
    )
    args = parser.parse_args()
    history, task = read_workload(args.target)

    capture_config = CaptureConfig.load()
    backend, execution = capture_config.connect()
    try:
        with TemporaryDirectory(prefix="memscope-replay-") as directory:
            trace = run(
                backend,
                execution,
                Path(directory) / "history.sqlite",
                task,
                history,
                capture_config=capture_config,
                worker=args.worker,
            )
    finally:
        completion = {
            capture_config.backend.id: backend.finish(),
            capture_config.execution.id: execution.finish(),
        }
    delivered = all(
        report is not None and report.delivery == "drained"
        for report in completion.values()
    )
    if args.trace_output is not None:
        trace["journal_delivery_confirmed"] = delivered
        trace["capture_completion"] = {
            source: asdict(report) if report is not None else None
            for source, report in completion.items()
        }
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
