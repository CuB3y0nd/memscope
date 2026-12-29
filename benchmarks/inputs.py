"""Frozen user turns admitted to the native replay and repair workflows."""

import json
from dataclasses import dataclass
from pathlib import Path

from memscope_runner.fields import items, optional_text, record, text


@dataclass(frozen=True)
class Message:
    """A user turn with its stable request label and original text."""

    message_id: str
    content: str
    remember_input: bool | None = None


@dataclass(frozen=True)
class Session:
    """Ordered turns sharing one application session and calendar day."""

    session_id: str
    reference_date: str | None
    messages: tuple[Message, ...]


@dataclass(frozen=True)
class History:
    """The scenario source and the exact ordered inputs, including follow-ups."""

    scenario_sha256: str
    history_id: str
    sessions: tuple[Session, ...]


def _remember_input(message: dict[str, object]) -> bool | None:
    """Read the optional native-write decision without changing old fixtures."""
    remember = message.get("remember_input")
    if remember is not None and type(remember) is not bool:
        raise ValueError("Expected a boolean native-write decision")
    return remember


def read_conversation(path: Path) -> History:
    """Open the frozen execution inputs used to qualify native checkpoints."""
    raw = record(json.loads(path.read_bytes()))
    if set(raw) != {"scenario_sha256", "history_id", "sessions"}:
        raise ValueError("Expected a frozen scenario history")
    sessions = []
    for entry in map(record, items(raw["sessions"])):
        messages = tuple(
            Message(
                text(message["message_id"]),
                text(message["content"]),
                _remember_input(message),
            )
            for message in map(record, items(entry["messages"]))
        )
        if not messages:
            raise ValueError("A session requires at least one user turn")
        sessions.append(
            Session(
                text(entry["session_id"]),
                optional_text(entry["reference_date"]),
                messages,
            )
        )
    if not sessions:
        raise ValueError("A scenario history requires at least one session")
    return History(
        text(raw["scenario_sha256"]), text(raw["history_id"]), tuple(sessions)
    )
