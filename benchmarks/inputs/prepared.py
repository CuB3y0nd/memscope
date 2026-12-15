"""Read source-normalized inputs admitted to the Benchmark Agent."""

import json
from pathlib import Path

from benchmarks.inputs.json_fields import (
    integer,
    items,
    optional_text,
    record,
    text,
)
from benchmarks.inputs.schema import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
)


def read_workload(path: Path) -> tuple[History, TaskInput]:
    """Load exactly one task and its prepared execution-side history.

    Args:
        path: File produced by the trusted benchmark preparation step.

    Returns:
        The allowed history prefix and the task that refers to it.

    Raises:
        ValueError: If parsing fails or the task and session prefix disagree.
        KeyError: If a required field is missing.
        OSError: If the workload file cannot be read.
    """
    history, task = read_prepared(path)
    if task is None:
        raise ValueError("The prepared input does not contain a task")
    return history, task


def read_prepared(path: Path) -> tuple[History, TaskInput | None]:
    """Read an ingestion history and the optional task at its exact cutoff."""
    with path.open(encoding="utf-8") as source:
        workload = record(json.load(source))
    raw_history = record(workload["history"])
    dataset = record(raw_history["dataset"])
    sessions = tuple(
        _session(record(value)) for value in items(raw_history["sessions"])
    )
    if not sessions:
        raise ValueError("Prepared history contains no sessions")
    history = History(
        DatasetRef(
            text(dataset["name"]),
            text(dataset["revision"]),
            text(dataset["variant"]),
            text(dataset["digest"]),
        ),
        text(raw_history["history_id"]),
        sessions,
    )
    if "task" not in workload:
        return history, None
    raw_task = record(workload["task"])
    task = TaskInput(
        text(raw_task["task_id"]),
        text(raw_task["history_id"]),
        text(raw_task["question"]),
        optional_text(raw_task["original_time"]),
        integer(raw_task["session_count"]),
    )
    if task.history_id != history.history_id or task.session_count != len(
        sessions
    ):
        raise ValueError("Prepared task and history prefix do not match")
    return history, task


def _session(raw: dict[str, object]) -> Session:
    """Reconstruct one text session while preserving source message order."""
    messages = tuple(
        Message(
            text(message["message_id"]),
            optional_text(message["original_role"]),
            optional_text(message["speaker"]),
            text(message["content"]),
            text(message["source_locator"]),
            optional_text(message.get("original_time")),
        )
        for message in map(record, items(raw["messages"]))
    )
    if not messages:
        raise ValueError("Prepared session contains no text turns")
    return Session(
        text(raw["session_id"]),
        optional_text(raw["original_time"]),
        messages,
        optional_text(raw.get("original_end_time")),
    )
