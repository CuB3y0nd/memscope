"""Convert original LongMemEval histories without selecting by answer labels."""

from datetime import datetime

from ..inputs import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
    items,
    record,
    text,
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
    sessions.sort(key=lambda session: _time(session.original_time))
    return History(dataset, question_id, tuple(sessions))


def load_task(history: History, row: dict[str, object]) -> TaskInput:
    """Bound the original history by the recorded question time."""
    asked_at = text(row["question_date"])
    cutoff = _time(asked_at)
    prefix = tuple(_time(session.original_time) for session in history.sessions)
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


def _time(value: str | None) -> datetime:
    day, _weekday, time = text(value).split()
    return datetime.strptime(f"{day} {time}", "%Y/%m/%d %H:%M")
