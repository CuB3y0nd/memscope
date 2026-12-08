"""Compare framework tool loops across native memory backends."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Literal

import pytest
from backends import Notes, qdrant_notes, sqlite_notes
from langchain.agents import create_agent
from langchain.messages import AIMessage, HumanMessage, ToolCall, ToolMessage
from langchain.tools import ToolRuntime, tool
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from memscope import Collector, RecallHit
from pydantic_ai import Agent, RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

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
    framework: Literal["langchain", "pydantic"]
    session_id: str
    collector: Collector | None = None


def save(app: AppContext, note_id: int, body: str) -> str:
    """Observe the actual application write after it commits."""
    committed = app.notes.save(note_id, body)
    if app.collector is not None:
        app.collector.record_write(str(note_id), committed, session_id=app.session_id)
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


@tool
def save_note(note_id: int, body: str, runtime: ToolRuntime[AppContext]) -> str:
    """Save a text note."""
    return save(runtime.context, note_id, body)


@tool
def find_notes(query: str, runtime: ToolRuntime[AppContext]) -> str:
    """Find notes that match a query."""
    return search(runtime.context, query)


def langchain(context: AppContext, *, read: bool) -> tuple[str, str]:
    """Drive the real LangChain loop with a fixed model response."""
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


def pydantic(context: AppContext, *, read: bool) -> tuple[str, str]:
    """Drive the real PydanticAI loop through the same application boundary."""

    def model(messages: list[ModelMessage], _: AgentInfo) -> ModelResponse:
        if any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
            return ModelResponse(parts=[TextPart("Done." if read else "Saved.")])
        return ModelResponse(
            parts=[
                ToolCallPart("find_notes", {"query": QUERY}, "call")
                if read
                else ToolCallPart(
                    "save_note", {"note_id": NOTE_ID, "body": BODY}, "call"
                )
            ]
        )

    agent = Agent(FunctionModel(model), deps_type=AppContext)

    @agent.tool
    def save_note(ctx: RunContext[AppContext], note_id: int, body: str) -> str:
        return save(ctx.deps, note_id, body)

    @agent.tool
    def find_notes(ctx: RunContext[AppContext], query: str) -> str:
        return search(ctx.deps, query)

    result = agent.run_sync("Save my preference.", deps=context)
    [reply] = [
        part
        for message in result.all_messages()
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]
    assert reply.tool_call_id == "call"
    assert isinstance(reply.content, str)
    return reply.content, result.output


def invoke(context: AppContext, *, read: bool = False) -> tuple[str, str]:
    """Return the actual tool result and final framework output."""
    run = langchain if context.framework == "langchain" else pydantic
    return run(context, read=read)


@pytest.fixture(autouse=True)
def disable_external_tracing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the compatibility test independent of host tracing credentials."""
    monkeypatch.delenv("LANGCHAIN_TRACING_V2", raising=False)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


@pytest.fixture(params=["langchain", "pydantic"])
def framework(request: pytest.FixtureRequest) -> Literal["langchain", "pydantic"]:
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
        expected_output = invoke(AppContext(baseline, framework, "session"))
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
                invoke(AppContext(observed, framework, "session", collector))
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
        invoke(AppContext(notes, framework, "session", collector))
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
            assert rejected_write(observed, framework, collector) == expected_error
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
        output = invoke(AppContext(baseline, framework, "session"), read=True)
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
                invoke(AppContext(observed, framework, "session", collector), read=True)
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
        "hits": [{"native_id": str(NOTE_ID), "text": BODY, "mutation_event_id": None}],
    }
