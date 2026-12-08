"""Verify that SDK capture preserves native behavior in both framework integrations."""

import json
import sqlite3
from pathlib import Path
from threading import Event
from typing import Literal

import pytest
from adapters import langchain_agent, pydantic_agent
from application import BODY, NOTE_ID, QUERY, AppContext
from backends import Notes, qdrant_notes, sqlite_notes
from memscope import Collector


def invoke(
    framework: Literal["langchain", "pydantic"],
    context: AppContext,
    *,
    read: bool = False,
) -> tuple[str, str]:
    """Return the actual tool result and final framework output."""
    if framework == "langchain":
        return langchain_agent.run(context, read=read)
    return pydantic_agent.run(context, read=read)


@pytest.fixture(autouse=True)
def disable_external_tracing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the compatibility test independent of host tracing credentials."""
    monkeypatch.delenv("LANGCHAIN_TRACING_V2", raising=False)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


@pytest.fixture(params=["langchain", "pydantic"])
def framework(
    request: pytest.FixtureRequest,
) -> Literal["langchain", "pydantic"]:
    """Exercise two real frameworks at the same application boundary."""
    if request.param == "langchain":
        return "langchain"
    assert request.param == "pydantic"
    return "pydantic"


def test_write_capture_keeps_agent_behavior_with_blocked_delivery(
    framework: Literal["langchain", "pydantic"], tmp_path: Path
) -> None:
    """Return the same result and perform the same native work under backpressure."""
    open_notes = qdrant_notes if framework == "langchain" else sqlite_notes
    with open_notes(tmp_path / "baseline", reject=False) as baseline:
        expected_output = invoke(framework, AppContext(baseline, "session"))
        expected_calls = baseline.calls()
        expected_state = baseline.read_all()
    assert expected_output == ("Saved note 7.", "Saved.")
    assert expected_state == {NOTE_ID: BODY}
    if framework == "langchain":
        assert [method for method, _, _ in expected_calls] == ["upsert"]
    else:
        assert [str(args[0]).split()[0] for _, args, _ in expected_calls] == [
            "BEGIN",
            "INSERT",
            "COMMIT",
        ]

    started, release, timed_out = Event(), Event(), Event()
    batches: list[bytes] = []

    def export(batch: bytes) -> bool:
        started.set()
        if not release.wait(timeout=5):
            timed_out.set()
            return False
        batches.append(batch)
        return True

    collector = Collector(export, capacity=1)
    try:
        with open_notes(tmp_path / "observed", reject=False) as observed:
            assert (
                invoke(framework, AppContext(observed, "session", collector))
                == expected_output
            )
            assert started.wait(timeout=5)
            assert not timed_out.is_set()
            assert observed.calls() == expected_calls
            assert observed.read_all() == expected_state
    finally:
        release.set()
        assert collector.close()

    [batch] = batches
    [event] = json.loads(batch)["events"]
    assert event["session_id"] == "session"
    assert event["payload"] == {
        "kind": "mutation",
        "native_id": str(NOTE_ID),
        "text": BODY,
    }


def rejected_write(
    notes: Notes,
    framework: Literal["langchain", "pydantic"],
    collector: Collector | None,
) -> tuple[type[Exception], str]:
    """Read the error at the real agent entry, with its native cause intact."""
    with pytest.raises((ValueError, sqlite3.IntegrityError)) as raised:
        invoke(framework, AppContext(notes, "session", collector))
    return type(raised.value), str(raised.value)


def test_failed_writes_keep_original_error_without_recording_a_commit(
    framework: Literal["langchain", "pydantic"], tmp_path: Path
) -> None:
    """Retain failure and native state when capture is enabled."""
    open_notes = qdrant_notes if framework == "langchain" else sqlite_notes
    with open_notes(tmp_path / "baseline", reject=True) as baseline:
        expected_error = rejected_write(baseline, framework, None)
        expected_calls = baseline.calls()
        expected_state = baseline.read_all()
    if framework == "langchain":
        assert expected_error[0] is ValueError
        assert [method for method, _, _ in expected_calls] == ["upsert"]
        assert expected_state == {}
    else:
        assert expected_error[0] is sqlite3.IntegrityError
        assert [str(args[0]).split()[0] for _, args, _ in expected_calls] == [
            "BEGIN",
            "INSERT",
            "ROLLBACK",
        ]
        assert expected_state == {NOTE_ID: "Existing note."}

    batches: list[bytes] = []

    def export(batch: bytes) -> bool:
        batches.append(batch)
        return True

    collector = Collector(export)
    try:
        with open_notes(tmp_path / "observed", reject=True) as observed:
            assert (
                rejected_write(observed, framework, collector) == expected_error
            )
            assert observed.calls() == expected_calls
            assert observed.read_all() == expected_state
    finally:
        assert collector.close()
    assert batches == []


def test_recall_capture_uses_only_the_original_backend_call(
    framework: Literal["langchain", "pydantic"], tmp_path: Path
) -> None:
    """Observe existing search results without extra native reads or writes."""
    open_notes = qdrant_notes if framework == "langchain" else sqlite_notes
    with open_notes(tmp_path / "baseline", reject=False) as baseline:
        baseline.save(NOTE_ID, BODY)
        offset = len(baseline.calls())
        output = invoke(framework, AppContext(baseline, "session"), read=True)
        expected_calls = baseline.calls()[offset:]
        if baseline.read_count is not None:
            assert baseline.read_count() == 1
    assert output == (BODY, "Done.")
    if framework == "langchain":
        assert [method for method, _, _ in expected_calls] == ["query_points"]
    else:
        assert [str(args[0]).split()[0] for _, args, _ in expected_calls] == [
            "BEGIN",
            "UPDATE",
            "COMMIT",
        ]

    batches: list[bytes] = []

    def export(batch: bytes) -> bool:
        batches.append(batch)
        return True

    collector = Collector(export)
    try:
        with open_notes(tmp_path / "observed", reject=False) as observed:
            observed.save(NOTE_ID, BODY)
            offset = len(observed.calls())
            assert (
                invoke(
                    framework,
                    AppContext(observed, "session", collector),
                    read=True,
                )
                == output
            )
            assert observed.calls()[offset:] == expected_calls
            assert observed.read_all() == {NOTE_ID: BODY}
            if observed.read_count is not None:
                assert observed.read_count() == 1
    finally:
        assert collector.close()

    [batch] = batches
    [event] = json.loads(batch)["events"]
    assert event["payload"] == {
        "kind": "retrieval",
        "query": QUERY,
        "hits": [
            {"native_id": str(NOTE_ID), "text": BODY, "mutation_event_id": None}
        ],
    }
