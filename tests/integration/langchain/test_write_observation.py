"""Drive a real LangChain tool loop through two native memory backends."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import pytest
from backends import Notes, qdrant_notes, sqlite_notes
from langchain.agents import create_agent
from langchain.messages import AIMessage, HumanMessage, ToolCall, ToolMessage
from langchain.tools import ToolRuntime, tool
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from memscope import Collector, RecallHit

NOTE_ID = 7
BODY = "Send notifications by email."
QUERY = "notifications"


class ToolCallingModel(GenericFakeChatModel):
    """Choose one fixed tool call and answer without invoking a provider."""

    def bind_tools(
        self,
        tools: Sequence[object],
        *,
        tool_choice: str | None = None,
        **kwargs: object,
    ) -> ToolCallingModel:
        """Keep the scripted responses when LangChain configures tools."""
        return self


@dataclass(frozen=True)
class AppContext:
    """Existing application dependencies passed in the framework context."""

    notes: Notes
    session_id: str
    collector: Collector | None = None


@tool
def save_note(note_id: int, body: str, runtime: ToolRuntime[AppContext]) -> str:
    """Save a text note."""
    app = runtime.context
    committed = app.notes.save(note_id, body)
    if app.collector is not None:
        app.collector.record_write(str(note_id), committed, session_id=app.session_id)
    return f"Saved note {note_id}."


@tool
def find_notes(query: str, runtime: ToolRuntime[AppContext]) -> str:
    """Find notes that match a query."""
    app = runtime.context
    returned = app.notes.recall(query)
    if app.collector is not None:
        hits: list[RecallHit] = [
            {"native_id": str(note_id), "text": body, "mutation_event_id": None}
            for note_id, body in returned
        ]
        app.collector.record_recall(query, hits, session_id=app.session_id)
    return "\n".join(body for _, body in returned)


def invoke(context: AppContext, *, read: bool = False) -> tuple[str, str]:
    """Return the actual tool result and final framework output."""
    selected = find_notes if read else save_note
    chat = ToolCallingModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="call",
                            name=selected.name,
                            args={"query": QUERY}
                            if read
                            else {"note_id": NOTE_ID, "body": BODY},
                        )
                    ],
                ),
                AIMessage(content="Done." if read else "Saved."),
            ]
        )
    )
    agent = create_agent(chat, tools=[selected], context_schema=AppContext)
    result = agent.invoke(
        {"messages": [HumanMessage(content="Save my preference.")]}, context=context
    )
    [reply] = [
        message for message in result["messages"] if isinstance(message, ToolMessage)
    ]
    assert reply.tool_call_id == "call"
    return reply.text, result["messages"][-1].text


@pytest.fixture(autouse=True)
def disable_external_tracing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the compatibility test independent of host tracing credentials."""
    monkeypatch.delenv("LANGCHAIN_TRACING_V2", raising=False)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


@pytest.fixture(params=["qdrant", "sqlite"])
def backend(request: pytest.FixtureRequest) -> str:
    """Exercise the same tool against a vector store and a custom SQL store."""
    assert isinstance(request.param, str)
    return request.param


def test_write_capture_keeps_agent_behavior_with_blocked_delivery(
    backend: str, tmp_path: Path
) -> None:
    """Return the same result and perform the same native work under backpressure."""
    open_notes = qdrant_notes if backend == "qdrant" else sqlite_notes
    with open_notes(tmp_path / "baseline", reject=False) as baseline:
        expected_output = invoke(AppContext(baseline, "session"))
        expected_calls = baseline.calls()
        expected_state = baseline.read_all()
    assert expected_output == ("Saved note 7.", "Saved.")
    assert expected_state == {NOTE_ID: BODY}
    if backend == "qdrant":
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
            assert invoke(AppContext(observed, "session", collector)) == expected_output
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
    notes: Notes, collector: Collector | None
) -> tuple[type[Exception], str]:
    """Read the error at the real agent entry, with its native cause intact."""
    with pytest.raises((ValueError, sqlite3.IntegrityError)) as raised:
        invoke(AppContext(notes, "session", collector))
    return type(raised.value), str(raised.value)


def test_failed_writes_keep_original_error_without_recording_a_commit(
    backend: str, tmp_path: Path
) -> None:
    """Retain failure and native state when capture is enabled."""
    open_notes = qdrant_notes if backend == "qdrant" else sqlite_notes
    with open_notes(tmp_path / "baseline", reject=True) as baseline:
        expected_error = rejected_write(baseline, None)
        expected_calls = baseline.calls()
        expected_state = baseline.read_all()
    if backend == "qdrant":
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
            assert rejected_write(observed, collector) == expected_error
            assert observed.calls() == expected_calls
            assert observed.read_all() == expected_state
    finally:
        assert collector.close()
    assert batches == []


def test_recall_capture_uses_only_the_original_backend_call(
    backend: str, tmp_path: Path
) -> None:
    """Observe existing search results without extra native reads or writes."""
    open_notes = qdrant_notes if backend == "qdrant" else sqlite_notes
    with open_notes(tmp_path / "baseline", reject=False) as baseline:
        baseline.save(NOTE_ID, BODY)
        offset = len(baseline.calls())
        output = invoke(AppContext(baseline, "session"), read=True)
        expected_calls = baseline.calls()[offset:]
        if baseline.read_count is not None:
            assert baseline.read_count() == 1
    assert output == (BODY, "Done.")
    if backend == "qdrant":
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
                invoke(AppContext(observed, "session", collector), read=True) == output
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
        "hits": [{"native_id": str(NOTE_ID), "text": BODY, "mutation_event_id": None}],
    }
