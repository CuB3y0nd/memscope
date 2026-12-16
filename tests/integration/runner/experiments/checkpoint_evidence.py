"""Register a Runner-observed before-task inventory in its own Journal."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from backends.mem0.suite.snapshots.replacement import bodies, points_digest
from fixtures.snapshots import import_snapshot
from qdrant_client.models import Record

from benchmarks.inputs.json_fields import items, record, text
from runner.restored.acceptance import AttemptJournal, CapturedRun
from runner.restored.checkpoint import CHECKPOINT_FILE, MAX_CHECKPOINT_BYTES


@dataclass(frozen=True)
class ObservedCheckpoint:
    """Owner-retained native readback received before the task was sent."""

    path: Path
    collection: str
    captured_at: str
    values: dict[str, str]
    length: int
    digest: str


def retain_checkpoint(
    raw: bytes,
    output: Path,
    collection: str,
    scope: str,
    count: int,
    points_sha256: str,
) -> ObservedCheckpoint:
    """Keep the supervisor frame on the owner side before opening task input."""
    payload = output / CHECKPOINT_FILE
    observed = verify_checkpoint(
        raw, payload, collection, scope, count, points_sha256
    )
    with payload.open("xb") as file:
        file.write(raw)
    return observed


def verify_checkpoint(
    raw: bytes,
    payload: Path,
    collection: str,
    scope: str,
    count: int,
    points_sha256: str,
) -> ObservedCheckpoint:
    """Verify both live and retained readbacks against the frozen native state."""
    if len(raw) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Checkpoint readback exceeds its admission budget")
    readback = record(json.loads(raw))
    rows = items(readback["points"])
    records = {
        str(point.id): point for point in map(Record.model_validate, rows)
    }
    records = dict(sorted(records.items()))
    if (
        readback["collection"] != collection
        or len(records) != len(rows)
        or len(records) != count
        or points_digest(records) != points_sha256
        or any(
            record(point.payload).get("user_id") != scope
            or record(point.payload).get("history_id") != scope
            for point in records.values()
        )
    ):
        raise ValueError(
            "The actual startup inventory differs from the approved native checkpoint"
        )

    return ObservedCheckpoint(
        payload,
        collection,
        text(readback["captured_at"]),
        bodies(records),
        len(raw),
        sha256(raw).hexdigest(),
    )


def register_checkpoint(
    observed: ObservedCheckpoint,
    journal: AttemptJournal,
    captured: CapturedRun,
    manifest_file: Path,
) -> tuple[dict[str, object], list[str]]:
    """Register the sealed owner readback at the matched actual task entry."""
    manifest_bytes = manifest_file.read_bytes()
    manifest = observed.path.parent / "checkpoint-manifest.json"
    with manifest.open("xb") as file:
        file.write(manifest_bytes)
    backend = journal.capture["backend"]["id"]
    receipt = import_snapshot(
        observed.path.parent,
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
                    for identity, body in observed.values.items()
                ],
            },
            "snapshot": {
                "native_scope": observed.collection,
                "scope_lifecycle": str(uuid4()),
                "captured_at": observed.captured_at,
                "through": captured.start_position,
                "through_event": {
                    "source_id": journal.capture["execution"]["id"],
                    "event_id": captured.start_event_id,
                },
                "artifacts": [
                    {
                        "name": observed.path.name,
                        "byte_length": str(observed.length),
                        "sha256": observed.digest,
                    },
                    {
                        "name": manifest.name,
                        "byte_length": str(len(manifest_bytes)),
                        "sha256": sha256(manifest_bytes).hexdigest(),
                    },
                ],
            },
        },
    )
    return {"source_id": backend, "event_id": receipt["event_id"]}, list(
        observed.values.values()
    )
