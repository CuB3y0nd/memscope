"""History and task data supplied to a benchmark Target."""

from dataclasses import dataclass
from datetime import datetime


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
