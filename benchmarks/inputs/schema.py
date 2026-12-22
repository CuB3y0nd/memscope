"""History and task data supplied to a benchmark Target."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby

_ENGLISH_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_HALUMEM_TIME = re.compile(
    r"([A-Z][a-z]{2}) ([0-9]{2}), ([0-9]{4}), ([0-9]{2}:[0-9]{2}:[0-9]{2})"
)


@dataclass(frozen=True)
class DatasetRef:
    """Identity of the pinned upstream input used to prepare a workload.

    Attributes:
        name: Upstream dataset name.
        revision: Exact upstream revision.
        variant: Dataset variant, such as HaluMem-Medium.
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
        original_time: Published turn time when available.
    """

    message_id: str
    original_role: str | None
    speaker: str | None
    content: str
    source_locator: str
    original_time: str | None = None


@dataclass(frozen=True)
class Session:
    """One source session in replay order.

    Attributes:
        session_id: Identifier from the source format.
        original_time: Timestamp exactly as published, when present.
        messages: Original text turns in session order.
        original_end_time: Published end of the session when available.
    """

    session_id: str
    original_time: str | None
    messages: tuple[Message, ...]
    original_end_time: str | None = None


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
        value: Published ISO or HaluMem timestamp.

    Returns:
        The parsed datetime with its original offset if provided.

    Raises:
        ValueError: If no supported source format can parse the timestamp.
    """
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        pass
    try:
        if match := _HALUMEM_TIME.fullmatch(value):
            month = _ENGLISH_MONTHS.index(match[1]) + 1
            return datetime.fromisoformat(
                f"{match[3]}-{month:02d}-{match[2]}T{match[4]}"
            )
    except ValueError as error:
        raise ValueError("Unsupported source timestamp") from error
    raise ValueError("Unsupported source timestamp")


def source_date(value: str | None) -> str | None:
    """Return the source calendar day at its original offset, when supplied."""
    return (
        source_datetime(value).date().isoformat() if value is not None else None
    )


def ingestion_batches(
    session: Session,
) -> Iterator[tuple[str | None, tuple[Message, ...]]]:
    """Keep consecutive original messages together at their reference date.

    Prefer a message's own source time. A missing message timestamp may use
    its actual session date. Preserve unknown session time, source order,
    and date precision.
    """
    session_date = source_date(session.original_time)

    def reference_date(message: Message) -> str | None:
        return source_date(message.original_time) or session_date

    for day, group in groupby(session.messages, key=reference_date):
        yield day, tuple(group)
