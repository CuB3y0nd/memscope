"""Check a real benchmark inventory on a separately restored Mem0 copy."""

import json
import os
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures.selected_checks import spec
from fixtures.snapshots import import_snapshot
from httpx import ReadTimeout
from memscope import MemScope
from qdrant_client.models import ExtendedPointId
from replay.application import ReferenceTarget
from replay.memory.store import Memory, open_store
from replay.model.answer import open_model
from replay.protocol import parse_request
from suite.snapshots.paired import WorkloadBinding, capture_pair, restore_pair
from transport.http import (
    EXECUTION_SOURCE,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)
from transport.sdk import sdk_configuration

from benchmarks.application import requests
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


def task_entry(trace: dict[str, object]) -> WireObject:
    """Return the actual committed task entry from this small isolated replay."""
    page: WireObject = request(
        "events?include_runs=true&limit=100", token=READ_TOKEN
    )
    entries: list[WireObject] = [
        row
        for row in page["events"]
        if row["source_id"] == EXECUTION_SOURCE
        and row["observation"].get("run_id") == trace["run_id"]
        and row["observation"]["payload"]["kind"] == "task_started"
    ]
    (entry,) = entries
    return entry


def main() -> None:
    """Freeze the full native state and verify the exact submitted rule operands."""
    workload_path, reference_path, report = map(Path, sys.argv[1:])
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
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
        with sdk_configuration(directory), open_model(ollama) as model:
            sdk = MemScope()
            try:
                with open_store(directory / "source.sqlite", ollama, port) as (
                    source,
                    _,
                ):
                    target = ReferenceTarget(
                        source, model, sdk, historical_dates=True
                    )
                    for frame in inputs[:-1]:
                        target.handle(frame)
                    artifact = capture_pair(
                        source, bundle, binding, port, ollama_url=ollama
                    )
                with restore_pair(
                    artifact,
                    binding,
                    scratch=directory,
                    ollama_url=ollama,
                    qdrant_port=port,
                ) as restored:
                    target = ReferenceTarget(
                        restored, model, sdk, historical_dates=True
                    )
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
                completion = sdk.finish()
        assert all(
            source and source.delivery == "drained"
            for source in completion.values()
        )
        entry = task_entry(trace)
        run = request(
            f"runs/{EXECUTION_SOURCE}/{trace['run_id']}", token=READ_TOKEN
        )
        assert run["result"]["outcome"] in ("completed", "failed")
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
        with report.open("x", encoding="utf-8") as output:
            json.dump(
                {
                    "records": len(records),
                    "subject": pending["subject"],
                    "through": entry["position"],
                    "predicate": predicate,
                    "status": "pending_independent_review",
                    "task_outcome": run["result"]["outcome"],
                },
                output,
                indent=2,
            )
        print(
            f"Real restored Mem0 check matched all {len(records)} native records to the approved task-entry snapshot."
        )


if __name__ == "__main__":
    main()
