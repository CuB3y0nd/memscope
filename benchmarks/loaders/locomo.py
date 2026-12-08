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
    """Use the original session indices and keep time as provided."""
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
    """Apply the offline end-of-conversation QA cutoff."""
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
