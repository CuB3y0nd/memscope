"""Bind Runner-owned native readbacks and mutation receipts to their Journals."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from journal_evidence import journal_reader, save_journal
from memscope.capture.completion import ProducerCompletion
from qdrant_client.models import Record

from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.runner.journal import AttemptJournal
from benchmarks.runner.mem0.comparison import Comparison
from benchmarks.runner.mem0.paired import PairedSnapshot
from benchmarks.runner.mem0.replacement import bodies, points_digest
from benchmarks.runner.restored.checkpoint import (
    CHECKPOINT_FILE,
    MAX_CHECKPOINT_BYTES,
)
from benchmarks.runner.restored.verification import CapturedRun
from benchmarks.runner.snapshot import import_snapshot


def retain_native_journal(
    journal: AttemptJournal, path: Path
) -> list[dict[str, object]]:
    """Retain the authorized source events and their complete content."""
    save_journal(
        journal_reader(journal.port, journal.read_token),
        journal.capture["backend"]["id"],
        journal.capture["execution"]["id"],
        None,
        path,
    )
    return list(
        map(record, items(record(json.loads(path.read_bytes()))["events"]))
    )


def confirmed_replacement(
    journal: AttemptJournal,
    completed: dict[str, ProducerCompletion | None],
    comparison: Comparison,
    path: Path,
) -> dict[str, str]:
    """Require a settled capture and exactly one matching standalone write."""
    backend = journal.capture["backend"]["id"]
    save_private(
        path.with_name("mutation-completion.json"),
        {
            source: asdict(report) if report is not None else None
            for source, report in completed.items()
        },
    )
    events = retain_native_journal(journal, path)
    if backend not in completed or any(
        report is None
        or report.delivery != "drained"
        or report.earlier_epochs_omitted
        or report.known_lost
        or report.unconfirmed
        or report.unsettled
        for report in completed.values()
    ):
        raise ValueError("The native update lacks settled evidence")
    event = comparison.mutation_reference(list(events), "treatment", backend)
    return {"source_id": backend, "event_id": text(event)}


def register_original(
    journal: AttemptJournal,
    artifact: PairedSnapshot,
    collection: str,
    values: dict[str, str],
    captured: str,
    rows: list[dict[str, object]],
) -> None:
    """Record the approved bodies before any task can provide an inventory anchor."""
    anchor = max(rows, key=lambda row: int(text(row["position"])))
    manifest = artifact.directory / "manifest.json"
    # An inventory anchor requires a real task start. The ingestion-only
    # baseline instead supplies a record readback for each observed body.
    lifecycle = str(uuid4())
    for index, (identity, value) in enumerate(values.items()):
        import_snapshot(
            artifact.directory,
            {
                "schema_version": 1,
                "source_id": journal.capture["backend"]["id"],
                "event_id": str(uuid4()),
                "readback": {
                    "kind": "record",
                    "native_id": identity,
                    "text": value,
                },
                "snapshot": {
                    "native_scope": collection,
                    "scope_lifecycle": lifecycle,
                    "captured_at": captured,
                    "through": anchor["position"],
                    "through_event": {
                        "source_id": anchor["source_id"],
                        "event_id": record(anchor["observation"])["event_id"],
                    },
                    "artifacts": [
                        {
                            "name": "manifest.json",
                            "sha256": artifact.sha256,
                            "byte_length": str(manifest.stat().st_size),
                        }
                    ],
                },
            },
        )
        (artifact.directory / "journal-import.json").rename(
            artifact.directory.parent / f"readback-{index}.json"
        )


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
    approved: dict[str, object],
) -> ObservedCheckpoint:
    """Keep the supervisor frame on the owner side before opening task input."""
    if len(raw) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Checkpoint readback exceeds its admission budget")
    payload = output / CHECKPOINT_FILE
    with payload.open("xb") as file:
        file.write(raw)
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
