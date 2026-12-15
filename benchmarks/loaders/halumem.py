"""Read published HaluMem sessions and their original post-session tasks."""

import json
import re
from collections.abc import Iterator
from datetime import datetime
from typing import BinaryIO

from benchmarks.inputs.json_fields import items, optional_text, record, text
from benchmarks.inputs.schema import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
    source_datetime,
)

type TaskSelector = tuple[str, int, int]
type SourceRow = dict[str, object]
type LoadedCase = tuple[History, TaskInput, dict[str, object] | None]


def parse_selector(selector: str) -> TaskSelector:
    """Parse the original history ID and zero-based session and question indices."""
    match = re.fullmatch(r"([^#]+)#(0|[1-9][0-9]*)#(0|[1-9][0-9]*)", selector)
    if match is None:
        raise ValueError("Use a HaluMem history ID, session, and question")
    return match[1], int(match[2]), int(match[3])


def history_rows(source: BinaryIO) -> Iterator[tuple[str, SourceRow]]:
    """Yield original histories in file order, rejecting ambiguous identities."""
    seen: set[str] = set()
    for line in source:
        row = record(json.loads(line))
        history_id = text(row["uuid"])
        if not history_id or history_id in seen:
            raise ValueError(
                "HaluMem has empty or duplicate original history IDs"
            )
        seen.add(history_id)
        yield history_id, row


def read_rows(source: BinaryIO, history_ids: set[str]) -> dict[str, SourceRow]:
    """Read selected original rows while checking the full file for duplicates."""
    rows = {
        history_id: row
        for history_id, row in history_rows(source)
        if history_id in history_ids
    }
    if missing := history_ids - rows.keys():
        raise ValueError(f"HaluMem history not found: {min(missing)}")
    return rows


def load_history(
    dataset: DatasetRef,
    history_id: str,
    row: SourceRow,
    count: int | None = None,
) -> History:
    """Normalize the original history in publisher order.

    A task loader separately establishes its temporal cutoff. An
    ingestion-only workload preserves the published order and does not
    infer a different order from overlapping timestamps.
    """
    sessions = items(row["sessions"])
    if not sessions or (count is not None and not 1 <= count <= len(sessions)):
        raise ValueError("HaluMem history has no sessions at this cutoff")
    return History(
        dataset,
        history_id,
        tuple(
            _load_session(history_id, index, record(session))
            for index, session in enumerate(sessions[:count])
        ),
    )


def load_case(
    dataset: DatasetRef,
    row: SourceRow,
    selector: TaskSelector,
    max_sessions: int,
    *,
    export_labels: bool,
) -> LoadedCase:
    """Normalize a whole post-session prefix and optional evaluator material.

    The publisher asks the questions attached to each session after ingesting
    that session. Preserve complete history in publisher order and use the
    question's attachment as its cutoff. The publisher supplies no separate
    question timestamp.

    Raises:
        ValueError: If the task is unavailable, its prefix exceeds the budget,
            or original times and text cannot describe a complete prefix.
        KeyError: If a required original field is missing.
    """
    history_id, session_index, question_index = selector
    session_count = session_index + 1
    if session_count > max_sessions:
        raise ValueError("HaluMem history prefix exceeds the manifest budget")
    sessions = items(row["sessions"])
    if session_index >= len(sessions):
        raise ValueError("HaluMem question session not found")
    question_session = record(sessions[session_index])
    questions = items(question_session.get("questions", []))
    if question_index >= len(questions):
        raise ValueError("HaluMem question not found in the selected session")
    question = record(questions[question_index])
    content = text(question["question"])
    if not content.strip():
        raise ValueError("HaluMem question contains no text")

    prefix = list(map(record, sessions[:session_count]))
    history = load_history(dataset, history_id, row, session_count)
    normalized = history.sessions
    for left, right in zip(normalized, normalized[1:], strict=False):
        left_end = _published_time(text(left.original_end_time))
        right_start = _published_time(text(right.original_time))
        if left_end > right_start:
            raise ValueError(
                "HaluMem session prefix overlaps or is out of order"
            )
    if session_count < len(sessions):
        next_start = _published_time(
            text(record(sessions[session_count])["start_time"])
        )
        if _published_time(text(normalized[-1].original_end_time)) > next_start:
            raise ValueError(
                "HaluMem question cutoff overlaps the next session"
            )

    task = TaskInput(
        f"{history_id}#{session_index}#{question_index}",
        history_id,
        content,
        None,
        session_count,
    )
    labels: dict[str, object] | None = None
    if export_labels:
        labels = {
            "reference_answer": text(question["answer"]),
            "answer_evidence": items(question["evidence"]),
            "memory_annotations": {
                session.session_id: items(original["memory_points"])
                for session, original in zip(normalized, prefix, strict=True)
            },
        }
    return history, task, labels


def _published_time(value: str) -> datetime:
    result = source_datetime(value)
    if result.tzinfo is not None:
        raise ValueError("HaluMem publishes local times without offsets")
    return result


def _load_session(history_id: str, index: int, row: SourceRow) -> Session:
    session_id = f"sessions/{index}"
    start = text(row["start_time"])
    end = text(row["end_time"])
    previous, stop = _published_time(start), _published_time(end)
    if stop < previous:
        raise ValueError("HaluMem session ends before it starts")
    messages = []
    for position, turn in enumerate(map(record, items(row["dialogue"]))):
        if turn.keys() - {
            "role",
            "content",
            "speaker",
            "timestamp",
            "dialogue_turn",
        }:
            raise ValueError("HaluMem turn has unsupported fields")
        role = text(turn["role"])
        content = text(turn["content"])
        at = text(turn["timestamp"])
        when = _published_time(at)
        if role not in ("user", "assistant") or not content.strip():
            raise ValueError("HaluMem turn has an unsupported role or text")
        if not previous <= when <= stop:
            raise ValueError(
                "HaluMem turn is out of order or outside its session"
            )
        previous = when
        message_id = f"{session_id}/dialogue/{position}"
        messages.append(
            Message(
                message_id,
                role,
                optional_text(turn.get("speaker")),
                content,
                f"{history_id}/{message_id}",
                at,
            )
        )
    if not messages:
        raise ValueError("HaluMem session contains no text turns")
    return Session(session_id, start, tuple(messages), end)
