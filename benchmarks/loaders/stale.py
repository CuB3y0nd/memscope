"""Prepare published STALE probes with their original ordered conversation."""

import json
from datetime import datetime
from typing import BinaryIO

from benchmarks.inputs.json_fields import integer, items, record, text
from benchmarks.inputs.schema import (
    DatasetRef,
    History,
    Message,
    Session,
    TaskInput,
)

_PROBES = ("dim1_query", "dim2_query", "dim3_query")


def load_cases(
    source: BinaryIO,
    dataset: DatasetRef,
    task_ids: tuple[str, ...],
    max_sessions: int,
    session_count: int | None,
    *,
    export_labels: bool,
) -> list[tuple[History, TaskInput, dict[str, object] | None]]:
    """Project the verified JSON array into one authorized task per probe.

    The publisher attaches probes to the end of the complete conversation.
    A manifest may authorize an explicitly reduced development prefix
    through both source observations. In both cases, the probe has no
    separately published timestamp.

    Raises:
        ValueError: A selector or published history is invalid or exceeds the
            declared limit.
        KeyError: The source omits a required field.
    """
    selectors = [_parse_selector(task_id) for task_id in task_ids]
    requested = {history_id for history_id, _ in selectors}
    rows = _read_rows(source, requested)
    histories = {
        history_id: _history(
            dataset, history_id, row, max_sessions, session_count
        )
        for history_id, row in rows.items()
    }
    cases = []
    for task_id, (history_id, probe) in zip(task_ids, selectors, strict=True):
        row = rows[history_id]
        history, evidence = histories[history_id]
        question = text(record(row["probing_queries"])[probe])
        if not question.strip():
            raise ValueError("STALE probe contains no question")
        task = TaskInput(
            task_id, history_id, question, None, len(history.sessions)
        )
        labels: dict[str, object] | None = None
        if export_labels:
            labels = {
                "reference_answer": None,
                "answer_evidence": {
                    **evidence,
                    "probe": probe,
                    "type": text(row["type"]),
                    "explanation": text(row["explanation"]),
                },
            }
        cases.append((history, task, labels))
    return cases


def _parse_selector(task_id: str) -> tuple[str, str]:
    history_id, _, probe = task_id.partition("#")
    if not history_id or probe not in _PROBES:
        raise ValueError("Use a STALE history ID and published probe name")
    return history_id, probe


def _read_rows(
    source: BinaryIO, requested: set[str]
) -> dict[str, dict[str, object]]:
    selected = {}
    seen: set[str] = set()
    for row in map(record, items(json.load(source))):
        identity = text(row["uid"])
        if not identity or identity in seen:
            raise ValueError(
                "STALE has empty or duplicate original history IDs"
            )
        seen.add(identity)
        if identity in requested:
            selected[identity] = row
    if missing := requested - selected.keys():
        raise ValueError(f"STALE history not found: {min(missing)}")
    return selected


def _history(
    dataset: DatasetRef,
    history_id: str,
    row: dict[str, object],
    max_sessions: int,
    session_count: int | None,
) -> tuple[History, dict[str, object]]:
    published = items(row["haystack_session"])
    times = tuple(map(text, items(row["timestamps"])))
    if not published or len(times) != len(published):
        raise ValueError(
            "STALE timestamps must identify each published session"
        )
    clocks = tuple(map(_published_time, times))
    if any(a > b for a, b in zip(clocks, clocks[1:], strict=False)):
        raise ValueError("STALE sessions are not in chronological order")

    count = len(published) if session_count is None else session_count
    if count > max_sessions or not 0 < count <= len(published):
        raise ValueError(
            "STALE history prefix exceeds the replay or source budget"
        )
    indices = tuple(map(integer, items(row["relevant_session_index"])))
    if len(indices) != 2 or not 0 <= indices[0] < indices[1] < len(published):
        raise ValueError(
            "STALE conflict indices must identify two ordered sessions"
        )
    if indices[1] >= count:
        raise ValueError("The STALE cutoff excludes a source observation")

    sessions = tuple(
        _session(history_id, index, times[index], value)
        for index, value in enumerate(published[:count])
    )
    evidence = {}
    for name, index in zip(("M_old", "M_new"), indices, strict=True):
        fact = text(row[name])
        _require_observation(fact, sessions[index])
        evidence[name] = fact
    return History(dataset, history_id, sessions), {
        **evidence,
        "relevant_session_index": indices,
    }


def _published_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if (
        parsed.tzinfo is not None
        or parsed.isoformat(sep=" ", timespec="minutes") != value
    ):
        raise ValueError("STALE timestamps must use the published local minute")
    return parsed


def _session(history_id: str, index: int, at: str, raw: object) -> Session:
    session_id = f"haystack_session/{index}"
    messages = []
    for position, turn in enumerate(map(record, items(raw))):
        if turn.keys() != {"role", "content"}:
            raise ValueError("STALE turn has unsupported fields")
        role = text(turn["role"])
        content = text(turn["content"])
        if role not in ("user", "assistant") or not content.strip():
            raise ValueError("STALE turn has an unsupported role or text")
        identity = f"{session_id}/{position}"
        messages.append(
            Message(identity, role, None, content, f"{history_id}/{identity}")
        )
    if not messages:
        raise ValueError("STALE session contains no source turns")
    return Session(session_id, at, tuple(messages))


def _require_observation(fact: str, session: Session) -> None:
    if not fact.strip() or not any(
        turn.original_role == "user" and fact in turn.content
        for turn in session.messages
    ):
        raise ValueError("STALE annotation has no matching user source turn")
