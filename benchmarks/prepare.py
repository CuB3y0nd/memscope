"""Prepare a trusted dataset selection and hand off each allowed history prefix."""

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal
from uuid import uuid4

from .inputs import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
    integer,
    items,
    record,
    text,
)
from .loaders import locomo, longmemeval


@dataclass(frozen=True)
class Manifest:
    """A locked dataset, case split, and replay limit."""

    dataset: DatasetRef
    format: Literal["longmemeval", "locomo"]
    file: str
    bytes: int
    split: str
    task_ids: tuple[str, ...]
    max_sessions: int
    timeout_seconds: int


@dataclass(frozen=True)
class PreparedCase:
    """The input file for one run and the trusted record of how it was prepared."""

    input: Path
    provenance: Path


def load_manifest(path: Path) -> Manifest:
    """Read one frozen development or evaluation selection."""
    with path.open(encoding="utf-8") as source:
        fields = record(json.load(source))
    raw_format = text(fields["format"])
    if raw_format == "longmemeval":
        data_format: Literal["longmemeval", "locomo"] = "longmemeval"
    elif raw_format == "locomo":
        data_format = "locomo"
    else:
        raise ValueError(f"Unsupported benchmark format {raw_format}")
    task_ids = tuple(map(text, items(fields["task_ids"])))
    file = text(fields["file"])
    byte_count = integer(fields["bytes"])
    max_sessions = integer(fields["max_sessions"])
    timeout_seconds = integer(fields["timeout_seconds"])
    if not (
        file == Path(file).name
        and 0 < byte_count <= 512 * 1024 * 1024
        and 0 < max_sessions
        and 0 < timeout_seconds
        and task_ids
        and len(set(task_ids)) == len(task_ids)
    ):
        raise ValueError("Invalid manifest inputs or replay budget")
    return Manifest(
        DatasetRef(
            text(fields["dataset"]),
            text(fields["revision"]),
            text(fields["variant"]),
            text(fields["sha256"]),
        ),
        data_format,
        file,
        byte_count,
        text(fields["split"]),
        task_ids,
        max_sessions,
        timeout_seconds,
    )


def prepare_cases(
    manifest: Manifest,
    dataset: Path,
    destination: Path,
    selection: tuple[str, ...],
    *,
    export_labels: bool,
) -> dict[str, PreparedCase]:
    """Emit one mountable input per task, with mapping and labels kept apart."""
    if not selection or not set(selection) <= set(manifest.task_ids):
        raise ValueError("Choose a task from the pinned manifest")
    with dataset.open("rb") as source:
        if (
            dataset.stat().st_size != manifest.bytes
            or hashlib.file_digest(source, "sha256").hexdigest()
            != manifest.dataset.digest
        ):
            raise ValueError("Dataset size or SHA-256 differs from the manifest")
        source.seek(0)
        entries = items(json.load(source))
    column = "question_id" if manifest.format == "longmemeval" else "sample_id"
    rows = {text(row[column]): row for row in map(record, entries)}
    if len(rows) != len(entries):
        raise ValueError("Dataset contains duplicate original record IDs")

    normalized: dict[str, History] = {}
    prepared: dict[str, PreparedCase] = {}
    destination.mkdir(mode=0o700)
    for selector in selection:
        source_id, _, task_index = selector.partition("#")
        row = rows[source_id]
        if manifest.format == "locomo":
            if source_id not in normalized:
                normalized[source_id] = locomo.load_history(manifest.dataset, row)
            history = normalized[source_id]
            index = int(task_index)
            task = locomo.load_task(history, row, index)
            labels = record(items(row["qa"])[index])
        else:
            history = longmemeval.load_history(manifest.dataset, row)
            task = longmemeval.load_task(history, row)
            labels = row
        if not 0 < task.session_count <= manifest.max_sessions:
            raise ValueError(f"{selector}: history prefix exceeds the manifest budget")
        prepared[selector] = _export(
            destination,
            manifest,
            history,
            task,
            labels if export_labels else None,
        )
    return prepared


def _export(
    root: Path,
    manifest: Manifest,
    history: History,
    task: TaskInput,
    labels: dict[str, object] | None,
) -> PreparedCase:
    target_id = uuid4().hex
    history_id = uuid4().hex
    task_dir = root / target_id
    task_dir.mkdir(mode=0o700)
    source_sessions: dict[str, object] = {}
    target_sessions = []
    for original in history.sessions[: task.session_count]:
        session_id = uuid4().hex
        messages = []
        sources = {}
        for message in original.messages:
            opaque = uuid4().hex
            messages.append(
                Message(
                    opaque,
                    message.original_role,
                    message.speaker,
                    message.content,
                    opaque,
                )
            )
            sources[opaque] = {
                "message_id": message.message_id,
                "source_locator": message.source_locator,
            }
        target_sessions.append(
            Session(session_id, original.original_time, tuple(messages))
        )
        source_sessions[session_id] = {
            "session_id": original.session_id,
            "messages": sources,
        }

    target_file = task_dir / "input.json"
    _write(
        target_file,
        {
            "history": asdict(
                History(history.dataset, history_id, tuple(target_sessions))
            ),
            "task": asdict(
                TaskInput(
                    target_id,
                    history_id,
                    task.question,
                    task.original_time,
                    task.session_count,
                )
            ),
        },
    )
    provenance = task_dir / "provenance.json"
    _write(
        provenance,
        {
            "dataset": asdict(manifest.dataset),
            "split": manifest.split,
            "task_id": target_id,
            "source_task_id": task.task_id,
            "source_history_id": history.history_id,
            "session_count": task.session_count,
            "ingest": "one_native_add_per_session",
            "role_mapping": (
                "speaker-prefixed-user-v1"
                if manifest.format == "locomo"
                else "original-role-v1"
            ),
            "sessions": source_sessions,
        },
    )
    if labels is not None:
        evaluator = root / "evaluation"
        evaluator.mkdir(mode=0o700, exist_ok=True)
        _write(
            evaluator / f"{target_id}.json",
            {
                "task_id": target_id,
                "evaluator_id": "independent-qa-review",
                "source_task_id": task.task_id,
                "reference_answer": labels.get("answer"),
                "answer_evidence": labels.get(
                    "answer_session_ids", labels.get("evidence")
                ),
            },
        )
    return PreparedCase(target_file, provenance)


def _write(path: Path, value: dict[str, object]) -> None:
    with path.open("x", encoding="utf-8") as destination:
        json.dump(value, destination, ensure_ascii=False)
        destination.write("\n")
