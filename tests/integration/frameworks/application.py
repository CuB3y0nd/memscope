"""Shared note operations and SDK capture for both framework adapters."""

from dataclasses import dataclass

from backends import Notes
from memscope import Collector, RecallHit

NOTE_ID = 7
BODY = "Send notifications by email."
QUERY = "notifications"


@dataclass(frozen=True)
class AppContext:
    """Existing application dependencies passed in the framework context."""

    notes: Notes
    session_id: str
    collector: Collector | None = None


def save(app: AppContext, note_id: int, body: str) -> str:
    """Observe the actual application write after it commits."""
    committed = app.notes.save(note_id, body)
    if app.collector is not None:
        app.collector.record_write(
            str(note_id), committed, session_id=app.session_id
        )
    return f"Saved note {note_id}."


def search(app: AppContext, query: str) -> str:
    """Observe the application recall result without another native read."""
    returned = app.notes.recall(query)
    if app.collector is not None:
        hits: list[RecallHit] = [
            {"native_id": str(note_id), "text": body, "mutation_event_id": None}
            for note_id, body in returned
        ]
        app.collector.record_recall(query, hits, session_id=app.session_id)
    return "\n".join(body for _, body in returned)
