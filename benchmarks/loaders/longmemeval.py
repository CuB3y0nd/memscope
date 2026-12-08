"""Convert original LongMemEval histories without selecting by answer labels."""

from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.schema import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
    source_datetime,
)


def load_history(dataset: DatasetRef, row: dict[str, object]) -> History:
    """Sort original sessions by time and retain source order for ties."""
    question_id = text(row["question_id"])
    dates = items(row["haystack_dates"])
    session_ids = items(row["haystack_session_ids"])
    histories = items(row["haystack_sessions"])
    sessions: list[Session] = []
    for index, (date, session_id, turns) in enumerate(
        zip(dates, session_ids, histories, strict=True)
    ):
        original_id = text(session_id)
        messages = tuple(
            Message(
                f"{original_id}:{position}",
                text(turn["role"]),
                None,
                text(turn["content"]),
                f"{question_id}/haystack_sessions/{index}/{position}",
            )
            for position, turn in enumerate(map(record, items(turns)))
        )
        sessions.append(Session(original_id, text(date), messages))
    sessions.sort(
        key=lambda session: source_datetime(text(session.original_time))
    )
    return History(dataset, question_id, tuple(sessions))


def load_task(history: History, row: dict[str, object]) -> TaskInput:
    """Bound the original history by the recorded question time."""
    asked_at = text(row["question_date"])
    cutoff = source_datetime(asked_at)
    prefix = tuple(
        source_datetime(text(session.original_time))
        for session in history.sessions
    )
    if cutoff in prefix:
        raise ValueError(
            "Question and session share a timestamp with no turn-level cutoff"
        )
    return TaskInput(
        history.history_id,
        history.history_id,
        text(row["question"]),
        asked_at,
        sum(when < cutoff for when in prefix),
    )
