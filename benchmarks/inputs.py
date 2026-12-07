"""The data shared by prepared benchmark inputs and the reference Target."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class DatasetRef:
    """The pinned source and variant from which a workload was prepared."""

    name: str
    revision: str
    variant: str
    digest: str


@dataclass(frozen=True)
class Message:
    """An original text turn with its available identity."""

    message_id: str
    original_role: str | None
    speaker: str | None
    content: str
    source_locator: str


@dataclass(frozen=True)
class Session:
    """An ordered session and its recorded time, when available."""

    session_id: str
    original_time: str | None
    messages: tuple[Message, ...]


@dataclass(frozen=True)
class History:
    """A normalized conversation history from a pinned dataset."""

    dataset: DatasetRef
    history_id: str
    sessions: tuple[Session, ...]


@dataclass(frozen=True)
class TaskInput:
    """A question whose authorized input ends at an exclusive session boundary."""

    task_id: str
    history_id: str
    question: str
    original_time: str | None
    session_count: int


def record(value: object) -> dict[str, object]:
    """Require a JSON object."""
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError("Expected a JSON object")
    return value


def items(value: object) -> list[object]:
    """Require a JSON array."""
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array")
    return value


def text(value: object) -> str:
    """Require JSON text without coercing other values."""
    if not isinstance(value, str):
        raise ValueError("Expected JSON text")
    return value


def optional_text(value: object) -> str | None:
    """Preserve an absent source field."""
    return None if value is None else text(value)


def source_datetime(value: str) -> datetime:
    """Interpret a supported source timestamp without assigning a missing timezone."""
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        pass
    for format_string in ("%Y/%m/%d (%a) %H:%M", "%I:%M %p on %d %B, %Y"):
        try:
            return datetime.strptime(value, format_string)
        except ValueError:
            continue
    raise ValueError("Unsupported source timestamp")


def integer(value: object) -> int:
    """Require a non-boolean JSON integer."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("Expected a JSON integer")
    return value


def read_workload(path: Path) -> tuple[History, TaskInput]:
    """Read exactly one prepared task and the history prefix supplied to it."""
    with path.open(encoding="utf-8") as source:
        workload = record(json.load(source))
    raw_history = record(workload["history"])
    dataset = record(raw_history["dataset"])
    raw_task = record(workload["task"])
    task = TaskInput(
        text(raw_task["task_id"]),
        text(raw_task["history_id"]),
        text(raw_task["question"]),
        optional_text(raw_task["original_time"]),
        integer(raw_task["session_count"]),
    )
    sessions = tuple(
        _session(record(value)) for value in items(raw_history["sessions"])
    )
    if (
        task.history_id != raw_history["history_id"]
        or task.session_count != len(sessions)
        or not sessions
    ):
        raise ValueError("Prepared task and history prefix do not match")
    history = History(
        DatasetRef(
            text(dataset["name"]),
            text(dataset["revision"]),
            text(dataset["variant"]),
            text(dataset["digest"]),
        ),
        task.history_id,
        sessions,
    )
    return history, task


def _session(raw: dict[str, object]) -> Session:
    messages = tuple(
        Message(
            text(message["message_id"]),
            optional_text(message["original_role"]),
            optional_text(message["speaker"]),
            text(message["content"]),
            text(message["source_locator"]),
        )
        for message in map(record, items(raw["messages"]))
    )
    if not messages:
        raise ValueError("Prepared session contains no text turns")
    return Session(
        text(raw["session_id"]), optional_text(raw["original_time"]), messages
    )
