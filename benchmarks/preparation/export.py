"""Separate Target inputs, source mappings, and evaluator labels."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

from benchmarks.inputs.schema import (
    History,
    Message,
    Session,
    TaskInput,
    ingestion_batches,
)
from benchmarks.preparation.manifest import Manifest


@dataclass(frozen=True)
class PreparedCase:
    """Paths produced by trusted preparation for one replay.

    Attributes:
        input: Sanitized history and task supplied to the Target.
        provenance: Trusted original identifiers and role mapping retained by
            the launcher for reproduction.
    """

    input: Path
    provenance: Path


def export_case(
    root: Path,
    manifest: Manifest,
    history: History,
    task: TaskInput | None,
    labels: dict[str, object] | None,
) -> PreparedCase:
    """Write one executable workload and its separate provenance and labels.

    Args:
        root: Destination for a trusted preparation batch.
        manifest: Frozen dataset and replay settings.
        history: Normalized source history.
        task: Optional question and its authorized prefix of the history.
        labels: Independent evaluation fields, when requested.

    Returns:
        The two paths needed by the trusted replay launcher.

    Raises:
        OSError: If the replay directory or one of the new files cannot be created.
    """
    if labels is not None and task is None:
        raise ValueError("Evaluator labels require an original task")
    target_id = uuid4().hex
    history_id = uuid4().hex
    task_dir = root / target_id
    task_dir.mkdir(mode=0o700)
    source_sessions: dict[str, object] = {}
    target_sessions = []
    count = task.session_count if task else len(history.sessions)
    for original in history.sessions[:count]:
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
                    message.original_time,
                )
            )
            sources[opaque] = {
                "message_id": message.message_id,
                "source_locator": message.source_locator,
                "original_time": message.original_time,
            }
        target_sessions.append(
            Session(session_id, original.original_time, tuple(messages))
        )
        source_sessions[session_id] = {
            "session_id": original.session_id,
            "original_time": original.original_time,
            "original_end_time": original.original_end_time,
            "ingestion_batches": [
                {"reference_date": day, "message_count": len(messages)}
                for day, messages in ingestion_batches(original)
            ],
            "messages": sources,
        }

    target_file = task_dir / "input.json"
    workload: dict[str, object] = {
        "history": asdict(
            History(history.dataset, history_id, tuple(target_sessions))
        )
    }
    task_provenance: dict[str, object] = {}
    if task is not None:
        workload["task"] = asdict(
            TaskInput(
                target_id, history_id, task.question, task.original_time, count
            )
        )
        task_provenance = {"task_id": target_id, "source_task_id": task.task_id}
    _write(target_file, workload)
    provenance = task_dir / "provenance.json"
    _write(
        provenance,
        {
            "dataset": asdict(manifest.dataset),
            "split": manifest.split,
            **task_provenance,
            "source_history_id": history.history_id,
            "session_count": count,
            "ingest": (
                "one_native_add_per_date_batch"
                if any(
                    sum(1 for _ in ingestion_batches(session)) != 1
                    for session in target_sessions
                )
                else "one_native_add_per_session"
            ),
            "role_mapping": "original-role-v1",
            "sessions": source_sessions,
        },
    )
    if labels is not None and task is not None:
        evaluator = root / "evaluation"
        evaluator.mkdir(mode=0o700, exist_ok=True)
        _write(
            evaluator / f"{target_id}.json",
            {
                "task_id": target_id,
                "evaluator_id": "independent-qa-review",
                "source_task_id": task.task_id,
                **labels,
            },
        )
    return PreparedCase(target_file, provenance)


def _write(path: Path, value: dict[str, object]) -> None:
    with path.open("x", encoding="utf-8") as destination:
        json.dump(value, destination, ensure_ascii=False)
        destination.write("\n")
