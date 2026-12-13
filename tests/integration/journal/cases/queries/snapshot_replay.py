"""Check a real benchmark inventory on a separately restored Mem0 copy."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from fixtures.selected_checks import spec
from fixtures.snapshots import import_snapshot
from httpx import ReadTimeout
from journal_evidence import journal_reader, save_journal
from memscope import MemScope
from qdrant_client.models import ExtendedPointId
from replay.application import ReferenceTarget
from replay.memory.store import Memory, open_store
from replay.model.answer import open_model
from replay.protocol import parse_request
from suite.snapshots.paired import WorkloadBinding, capture_pair, restore_pair
from transport.http import (
    BASE_URL,
    EXECUTION_SOURCE,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)
from transport.sdk import sdk_configuration

from benchmarks.application import requests
from benchmarks.evaluators.journal import save_private
from benchmarks.evaluators.review import persist_review
from benchmarks.inputs.prepared import read_workload
from cases.queries.checks import identity
from cases.queries.snapshot_checks import approve, register_check


def read_inventory(store: Memory, scope: str) -> dict[str, str]:
    """Read every point in the exclusive restored collection without a search."""
    offset: ExtendedPointId | None = None
    records: dict[str, str] = {}
    native = store.vector_store
    while True:
        page, offset = native.client.scroll(
            native.collection_name, offset=offset, limit=256, with_vectors=False
        )
        for point in page:
            payload = point.payload or {}
            native_id = str(point.id)
            text = payload.get("data")
            assert isinstance(text, str) and native_id not in records
            assert payload.get("user_id") == scope == payload.get("history_id")
            records[native_id] = text
        if offset is None:
            assert native.client.count(
                native.collection_name, exact=True
            ).count == len(records)
            return dict(sorted(records.items()))


def task_entry(run: WireObject) -> WireObject:
    """Resolve the exact start from the observed run regardless of its page position."""
    event_id = run["start"]["event_id"]
    entry: WireObject = request(
        f"events/{EXECUTION_SOURCE}/{event_id}", token=READ_TOKEN
    )
    assert entry["observation"]["run_id"] == run["run_id"]
    assert entry["observation"]["payload"]["kind"] == "task_started"
    return entry


def main() -> None:
    """Freeze the full native state and verify the exact submitted rule operands."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--journal", type=Path, help="Retain the actual replay's Journal."
    )
    parser.add_argument(
        "--review",
        type=Path,
        help="Keep the Journal open for a review on stdin and save its receipt.",
    )
    args = parser.parse_args()
    workload_path, reference_path, report = (
        args.workload,
        args.reference,
        args.report,
    )
    outputs = [
        path for path in (report, args.journal, args.review) if path is not None
    ]
    if len(set(outputs)) != len(outputs) or any(
        not path.is_absolute() or path.exists() or not path.parent.is_dir()
        for path in outputs
    ):
        parser.error(
            "Outputs must be distinct, new absolute paths in existing directories"
        )
    reference_bytes = reference_path.read_bytes()
    reference = json.loads(reference_bytes)
    assert (
        isinstance(reference, list)
        and reference
        and all(isinstance(text, str) for text in reference)
    )
    port = int(os.environ["QDRANT_PORT"])
    ollama = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    history, _ = read_workload(workload_path)
    frames = list(requests(workload_path))
    inputs = [
        parse_request(frame, str(frame["request_id"])) for frame in frames
    ]
    binding = WorkloadBinding(
        sha256(workload_path.read_bytes()).hexdigest(),
        "original_history_prefix",
        history.history_id,
        tuple(session.session_id for session in history.sessions),
        "ollama",
    )
    with TemporaryDirectory() as scratch:
        directory = Path(scratch)
        bundle = directory / "baseline"
        rule = approve(directory)
        with sdk_configuration(directory):
            ingestion = MemScope()
            try:
                with (
                    open_store(directory / "source.sqlite", ollama, port) as (
                        source,
                        _,
                    ),
                    open_model(ollama) as model,
                ):
                    target = ReferenceTarget(
                        source, model, ingestion, historical_dates=True
                    )
                    assert target.backend_source == SOURCE_ID
                    for frame in inputs[:-1]:
                        target.handle(frame)
                    artifact = capture_pair(
                        source, bundle, binding, port, ollama_url=ollama
                    )
            finally:
                ingested = ingestion.finish()

            # A configured backend source binds to one live instance per SDK.
            # Reopen the model client with the restored instance's capture scope.
            execution = MemScope()
            try:
                with (
                    restore_pair(
                        artifact,
                        binding,
                        scratch=directory,
                        ollama_url=ollama,
                        qdrant_port=port,
                    ) as restored,
                    open_model(ollama) as model,
                ):
                    target = ReferenceTarget(
                        restored, model, execution, historical_dates=True
                    )
                    assert target.backend_source == SOURCE_ID
                    assert execution.source_of(model) == EXECUTION_SOURCE
                    collection = restored.vector_store.collection_name
                    records = read_inventory(restored, history.history_id)
                    captured_at = datetime.now(UTC).isoformat()
                    assert records
                    try:
                        target.handle(inputs[-1])
                    except ReadTimeout:
                        # A downstream answer can time out after the application
                        # records task entry. Verify the terminal event separately.
                        pass
                    assert (
                        read_inventory(restored, history.history_id) == records
                    )
                    trace = target.trace
                    assert trace is not None
            finally:
                completed = execution.finish()
        assert all(
            source and source.delivery == "drained"
            for source in (*ingested.values(), *completed.values())
        )
        run: WireObject = request(
            f"runs/{EXECUTION_SOURCE}/{trace['run_id']}", token=READ_TOKEN
        )
        entry = task_entry(run)
        assert run["result"]["outcome"] in ("completed", "failed")
        assert run["recalls"]["searches"] and run["contexts"]
        members = [
            {"event_id": identity(), "native_id": key, "text": text}
            for key, text in records.items()
        ]
        receipt = import_snapshot(
            bundle,
            {
                "schema_version": 1,
                "source_id": SOURCE_ID,
                "event_id": identity(),
                "readback": {"kind": "inventory", "records": members},
                "snapshot": {
                    "native_scope": collection,
                    "scope_lifecycle": identity(),
                    "captured_at": captured_at,
                    "through": entry["position"],
                    "through_event": {
                        "source_id": EXECUTION_SOURCE,
                        "event_id": entry["observation"]["event_id"],
                    },
                    "artifacts": [
                        {
                            "name": file.name,
                            "byte_length": str(file.stat().st_size),
                            "sha256": sha256(file.read_bytes()).hexdigest(),
                        }
                        for file in sorted(bundle.iterdir())
                    ],
                },
            },
        )
        registration = register_check(
            rule,
            {"source_id": SOURCE_ID, "event_id": receipt["event_id"]},
            reference,
        )
        pending = spec("pending", "--job-id", registration["job_id"])
        (predicate,) = pending["requests"]
        assert predicate["kind"] == "satisfies"
        assert (
            predicate["actual"] == list(records.values())
            and predicate["evidence"] == reference
        )
        if args.journal is not None:
            journal_port = urlsplit(BASE_URL).port
            assert journal_port is not None
            exported = save_journal(
                journal_reader(journal_port, READ_TOKEN),
                SOURCE_ID,
                EXECUTION_SOURCE,
                run["run_id"],
                args.journal,
            )
            assert exported is not None
            assert (
                exported["run_id"],
                exported["start"],
                exported["result"],
            ) == (
                run["run_id"],
                run["start"],
                run["result"],
            )
        save_private(
            report,
            {
                "records": len(records),
                "members": members,
                "subject": pending["subject"],
                "through": entry["position"],
                "predicate": predicate,
                "registration": registration,
                "pending": pending,
                "workload_sha256": binding.history_sha256,
                "reference_sha256": sha256(reference_bytes).hexdigest(),
                "status": "pending_independent_review",
                "task_outcome": run["result"]["outcome"],
            },
        )
        print(
            f"Real restored Mem0 check matched all {len(records)} native records to the approved task-entry snapshot.",
            flush=True,
        )
        if args.review is not None:
            print(
                "Read the private predicate and submit one independent review as JSON.",
                flush=True,
            )
            persist_review(
                Path(os.environ["MEMSCOPE_CLI"]),
                registration,
                pending,
                args.review,
                sys.stdin.buffer,
            )
            print(
                "The reviewed result was stored and read back from the Journal.",
                flush=True,
            )


if __name__ == "__main__":
    main()
