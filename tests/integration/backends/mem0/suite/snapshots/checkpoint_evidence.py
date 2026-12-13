"""Register a Runner-observed before-task inventory in its own Journal."""

import json
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from fixtures.snapshots import import_snapshot
from qdrant_client.models import Record
from runner.restored.acceptance import AttemptJournal, CapturedRun
from runner.restored.checkpoint import CHECKPOINT_FILE, MAX_CHECKPOINT_BYTES

from benchmarks.inputs.json_fields import items, record, text
from suite.snapshots.replacement import bodies, points_digest


def register_checkpoint(
    native: Path,
    output: Path,
    collection: str,
    scope: str,
    approved: dict[str, object],
    journal: AttemptJournal,
    captured: CapturedRun,
) -> tuple[dict[str, object], list[str]]:
    """Verify the actual startup readback and bind it to the correlated task."""
    with (native / CHECKPOINT_FILE).open("rb") as source:
        raw = source.read(MAX_CHECKPOINT_BYTES + 1)
    if len(raw) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Checkpoint readback exceeds its admission budget")
    readback = record(json.loads(raw))
    rows = items(readback["points"])
    records = {
        str(point.id): point for point in map(Record.model_validate, rows)
    }
    records = dict(sorted(records.items()))
    comparison = record(approved["comparison"])
    if (
        readback["collection"] != collection
        or len(records) != len(rows)
        or len(records) != approved["records"]
        or points_digest(records) != comparison["task_entry_points_sha256"]
        or any(
            record(point.payload).get("user_id") != scope
            or record(point.payload).get("history_id") != scope
            for point in records.values()
        )
    ):
        raise ValueError(
            "The actual startup inventory differs from the approved native checkpoint"
        )

    payload = output / CHECKPOINT_FILE
    with payload.open("xb") as file:
        file.write(raw)
    values = bodies(records)
    backend = journal.capture["backend"]["id"]
    receipt = import_snapshot(
        output,
        {
            "schema_version": 1,
            "source_id": backend,
            "event_id": str(uuid4()),
            "readback": {
                "kind": "inventory",
                "records": [
                    {
                        "event_id": str(uuid4()),
                        "native_id": identity,
                        "text": body,
                    }
                    for identity, body in values.items()
                ],
            },
            "snapshot": {
                "native_scope": collection,
                "scope_lifecycle": str(uuid4()),
                "captured_at": text(readback["captured_at"]),
                "through": captured.start_position,
                "through_event": {
                    "source_id": journal.capture["execution"]["id"],
                    "event_id": captured.start_event_id,
                },
                "artifacts": [
                    {
                        "name": payload.name,
                        "byte_length": str(len(raw)),
                        "sha256": sha256(raw).hexdigest(),
                    }
                ],
            },
        },
    )
    return {"source_id": backend, "event_id": receipt["event_id"]}, list(
        values.values()
    )
