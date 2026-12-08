"""History and task data supplied to a benchmark Target."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class DatasetRef:
    """Identity of the pinned upstream input used to prepare a workload.

    Attributes:
        name: Upstream dataset name.
        revision: Exact upstream revision.
        variant: Dataset variant, such as LongMemEval Oracle.
        digest: SHA-256 of the unmodified source file.
    """

    name: str
    revision: str
    variant: str
    digest: str


@dataclass(frozen=True)
class Message:
    """Original text turn with the identity available from the source.

    Attributes:
        message_id: Source-stable identifier for this turn.
        original_role: Source-provided application role, if present.
        speaker: Original speaker name when the source supplies one.
        content: Unmodified text of the turn.
        source_locator: Location of the turn in the original dataset record.
    """

    message_id: str
    original_role: str | None
    speaker: str | None
    content: str
    source_locator: str


@dataclass(frozen=True)
class Session:
    """One source session in replay order.

    Attributes:
        session_id: Identifier from the source format.
        original_time: Timestamp exactly as published, when present.
        messages: Original text turns in session order.
    """

    session_id: str
    original_time: str | None
    messages: tuple[Message, ...]


@dataclass(frozen=True)
class History:
    """Normalized sessions from a pinned dataset.

    Attributes:
        dataset: Provenance of the original source.
        history_id: Identity used to join a task to this conversation.
        sessions: Original sessions in the stable order defined by the loader.
    """

    dataset: DatasetRef
    history_id: str
    sessions: tuple[Session, ...]


@dataclass(frozen=True)
class TaskInput:
    """An original question and the session prefix the Target may receive.

    Attributes:
        task_id: Source-stable question identifier.
        history_id: Conversation this question belongs to.
        question: Unmodified task input.
        original_time: Source question timestamp, if supplied.
        session_count: Exclusive session cutoff. Use the first this many sessions.
    """

    task_id: str
    history_id: str
    question: str
    original_time: str | None
    session_count: int


def source_datetime(value: str) -> datetime:
    """Interpret a benchmark source timestamp for cutoff and calendar comparisons.

    Args:
        value: Published ISO, LongMemEval, or LoCoMo timestamp.

    Returns:
        The parsed datetime with its original offset if provided.

    Raises:
        ValueError: If no supported source format can parse the timestamp.
    """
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
