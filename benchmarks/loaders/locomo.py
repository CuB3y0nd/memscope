"""Convert LoCoMo's original conversation text and preserve both speakers."""

import re

from benchmarks.inputs.json_fields import items, optional_text, record, text
from benchmarks.inputs.schema import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
)


def load_history(dataset: DatasetRef, row: dict[str, object]) -> History:
    """Convert a LoCoMo conversation in original session and speaker order.

    Args:
        dataset: Identity of the pinned input file.
        row: Original sample with two speakers and indexed sessions.

    Returns:
        The conversation with each speaker, turn ID, and published time retained.
        The normalized turns carry speaker identities without assigning roles.

    Raises:
        ValueError: If session indices are incomplete or a turn is unsupported.
        KeyError: If a required source field is missing.
    """
    history_id = text(row["sample_id"])
    dialogue = record(row["conversation"])
    speakers = {text(dialogue["speaker_a"]), text(dialogue["speaker_b"])}
    indices = sorted(
        int(match[1])
        for key in dialogue
        if (match := re.fullmatch(r"session_(\d+)", key))
    )
    if indices != list(range(1, len(indices) + 1)):
        raise ValueError(f"{history_id} has incomplete session indices")
    sessions = []
    for index in indices:
        key = f"session_{index}"
        messages = []
        for position, turn in enumerate(map(record, items(dialogue[key]))):
            speaker = text(turn["speaker"])
            content = text(turn["text"])
            if speaker not in speakers or not content.strip():
                raise ValueError(
                    f"{history_id}/{key}/{position} has unsupported text input"
                )
            messages.append(
                Message(
                    text(turn["dia_id"]),
                    None,
                    speaker,
                    content,
                    f"{history_id}/{key}/{position}",
                )
            )
        sessions.append(
            Session(
                key,
                optional_text(dialogue.get(f"{key}_date_time")),
                tuple(messages),
            )
        )
    return History(dataset, history_id, tuple(sessions))


def load_task(
    history: History, row: dict[str, object], index: int
) -> TaskInput:
    """Build an offline QA task that sees the full published conversation.

    Args:
        history: Loaded history from this conversation.
        row: Original sample containing the question list.
        index: Zero-based index of the published question.

    Returns:
        The original question with an end-of-conversation session boundary.

    Raises:
        ValueError: If the question index is unavailable or a field is invalid.
        KeyError: If the question list or selected text is missing.
    """
    questions = items(row["qa"])
    if not 0 <= index < len(questions):
        raise ValueError(
            f"{history.history_id} has no question at index {index}"
        )
    question = record(questions[index])
    return TaskInput(
        f"{history.history_id}#{index}",
        history.history_id,
        text(question["question"]),
        None,
        len(history.sessions),
    )
