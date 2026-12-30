"""Keep committed changes and the actual extraction source distinct."""

import json
from contextlib import closing
from contextvars import ContextVar
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest
from httpx2 import Request, Response
from memscope import BusinessTime, MemScope
from memscope.capture.collector import Collector
from memscope.configuration import RevisionScope
from memscope.instrumentation.instances import Placement
from memscope.instrumentation.mem0.operation import MemoryCall
from memscope.instrumentation.mem0.receipts import observe_receipts
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, UpdateResult, UpdateStatus

if TYPE_CHECKING:
    from benchmark_agent.memory.store import Memory


from .provider import model_reply, openai_client


def test_ambiguous_upsert_cannot_prove_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A same-ID fallback can have overwritten a commit whose reply was lost."""
    batches: list[bytes] = []
    requests = 0

    def delivery(batch: bytes) -> bool:
        batches.append(batch)
        return True

    def native(*_: object, **_options: object) -> UpdateResult:
        nonlocal requests
        requests += 1
        if requests == 1:
            raise TimeoutError("Completion was not observed")
        return UpdateResult(
            status=UpdateStatus.COMPLETED, operation_id=requests
        )

    collector = Collector(delivery)
    scope = RevisionScope("memory", str(uuid4()))
    calls: ContextVar[MemoryCall | None] = ContextVar(
        "native_call", default=None
    )
    try:
        with closing(QdrantClient(":memory:")) as client:
            monkeypatch.setattr(client, "upsert", native)
            observe_receipts(
                client,
                Placement(object(), "memory"),
                "memory",
                calls,
                remote=True,
            )
            point = PointStruct(id=1, vector=[0.5], payload={"data": "A claim"})
            with calls.set(
                MemoryCall(
                    str(uuid4()), None, None, collector, scope, action="add"
                )
            ):
                with pytest.raises(TimeoutError):
                    client.upsert("memory", [point])
                client.upsert("memory", [point])
            with calls.set(
                MemoryCall(
                    str(uuid4()), None, None, collector, scope, action="add"
                )
            ):
                client.upsert("memory", [point.model_copy(update={"id": 2})])
    finally:
        collector.finish()
    ambiguous, created = [
        event["payload"]["native_write"]
        for batch in batches
        for event in json.loads(batch)["events"]
        if event["payload"]["kind"] == "mutation"
    ]
    assert ambiguous["position"] == "2" and "update" not in ambiguous
    assert created["position"] == "3" and created["update"] is False


def test_native_user_scope_requires_a_qualified_single_record_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Read the persisted user across runs without extending it to a batch."""
    batches: list[bytes] = []
    receipts = iter(range(1, 6))

    def delivery(batch: bytes) -> bool:
        batches.append(batch)
        return True

    def native(*_: object, **_options: object) -> UpdateResult:
        return UpdateResult(
            status=UpdateStatus.COMPLETED, operation_id=next(receipts)
        )

    collector = Collector(delivery)
    scope = RevisionScope("memory", str(uuid4()))
    calls: ContextVar[MemoryCall | None] = ContextVar(
        "native_call", default=None
    )
    point = PointStruct(
        id=1,
        vector=[0.5],
        payload={"data": "A claim", "user_id": "person", "run_id": "first"},
    )
    try:
        with closing(QdrantClient(":memory:")) as client:
            monkeypatch.setattr(client, "upsert", native)
            observe_receipts(
                client,
                Placement(object(), "memory"),
                "memory",
                calls,
                remote=True,
            )
            assert point.payload is not None
            with calls.set(
                MemoryCall(
                    str(uuid4()), None, None, collector, scope, action="add"
                )
            ):
                client.upsert("memory", [point])
                client.upsert(
                    "memory", [point, point.model_copy(update={"id": 2})]
                )
                for fields in (
                    {**point.payload, "run_id": "second"},
                    {**point.payload, "agent_id": None},
                    {**point.payload, "user_id": "é" * 65},
                ):
                    client.upsert(
                        "memory", [point.model_copy(update={"payload": fields})]
                    )
    finally:
        collector.finish()
    writes = [
        event["payload"]["native_write"]
        for batch in batches
        for event in json.loads(batch)["events"]
        if event["payload"]["kind"] == "mutation"
    ]
    assert [write.get("user_scope") for write in writes] == [
        "person",
        None,
        None,
        "person",
        None,
        None,
    ]


def test_write_source_is_the_extraction_that_produced_it(
    recorded: tuple[MemScope, list[dict[str, object]]],
    native_memory: "Memory",
) -> None:
    """Distinguish an inferred write from a manual write with identical text."""
    sdk, events = recorded
    fact = "The user's preferred tea is oolong."
    requests = 0

    def send(_: Request) -> Response:
        nonlocal requests
        requests += 1
        return Response(
            200,
            json=model_reply(
                {
                    "role": "assistant",
                    "content": json.dumps({"memory": [{"text": fact}]}),
                }
            ),
        )

    with openai_client("http://127.0.0.1:1/v1", send) as client:
        native_memory.llm.client = client
        assert sdk.instrument(native_memory) is native_memory
        assert sdk.source_of(native_memory) == "backend", sdk.issues
        native_memory.add(
            "I prefer oolong tea.", user_id="test-user", run_id="session"
        )
        native_memory.add(
            fact, user_id="test-user", run_id="session", infer=False
        )
        assert sdk.finish()["backend"] is not None

    payloads = [cast("dict[str, object]", event["payload"]) for event in events]
    [extraction] = [
        event
        for event, payload in zip(events, payloads, strict=True)
        if payload["kind"] == "operation" and payload.get("name") == "extract"
    ]
    writes = [payload for payload in payloads if payload["kind"] == "mutation"]
    assert requests == 1
    assert len(writes) == 2
    assert writes[0]["extraction_event_id"] == extraction["event_id"]
    assert "extraction_event_id" not in writes[1]


def test_native_history_keeps_the_exact_task_reference(
    recorded: tuple[MemScope, list[dict[str, object]]],
    native_memory: "Memory",
) -> None:
    """Distinguish two equal user messages without exposing their names to the model."""
    sdk, events = recorded
    body = "The pass is only valid today."
    requests: list[str] = []

    def respond(request: Request) -> Response:
        requests.append(request.content.decode())
        return Response(
            200,
            json=model_reply({"role": "assistant", "content": '{"memory":[]}'}),
        )

    with openai_client("http://127.0.0.1:1/v1", respond) as client:
        native_memory.llm.client = client
        sdk.instrument(native_memory)
        for date in ("2025-06-11", "2025-06-12"):
            with sdk.task(
                input={"question": body, "date": date},
                session_id="permits",
                business_time=BusinessTime.from_task_input(date="/date"),
            ) as task:
                name = task.memory_source_name("/question")
                assert name
                native_memory.add(
                    [{"role": "user", "content": body, "name": name}],
                    user_id="test-user",
                    run_id="permits",
                )
        native_memory.add(
            "Store this notice.", user_id="test-user", run_id="permits"
        )
        sdk.finish()

    starts = [
        event["event_id"]
        for event in events
        if isinstance(event["payload"], dict)
        and event["payload"]["kind"] == "task_started"
    ]
    extractions = [
        event["payload"]["inputs"]
        for event in events
        if isinstance(event["payload"], dict)
        and event["payload"].get("name") == "extract"
    ]
    assert len(requests) == len(extractions) == 3
    assert all("memscope:" not in request for request in requests)
    assert [
        origin["event_id"]
        for origin in extractions[-1]["recent_message_sources"]
    ] == starts
    assert extractions[-1]["recent_message_sources"][1]["start"] == len(
        f"user: {body}\nuser: ".encode()
    )


def test_shared_provider_does_not_publish_native_extraction_as_model_context(
    recorded: tuple[MemScope, list[dict[str, object]]],
    native_memory: "Memory",
) -> None:
    """Exercise both observer roles when Mem0 and the application share a client."""
    sdk, events = recorded
    requests: list[dict[str, object]] = []

    def send(request: Request) -> Response:
        requests.append(json.loads(request.content))
        return Response(
            200,
            json=model_reply(
                {
                    "role": "assistant",
                    "content": '{"memory": []}'
                    if len(requests) == 1
                    else "answer",
                }
            ),
        )

    with openai_client("http://127.0.0.1:1/v1", send) as client:
        native_memory.llm.client = client
        model, memory = sdk.instrument(client, native_memory)
        assert model is client and memory is native_memory
        assert sdk.source_of(memory) == "backend", sdk.issues
        with sdk.task(
            input="this question", session_id="actual-session"
        ) as scope:
            memory.add(
                "memory input", user_id="test-user", run_id="actual-session"
            )
            response = model.chat.completions.create(
                model="test",
                messages=[{"role": "user", "content": "answer this"}],
            )
            assert response.choices[0].message.content == "answer"
            scope.record_result("done")
        completion = sdk.finish()
    assert len(requests) == 2
    assert completion["backend"] is not None
    assert completion["backend"].known_lost == 1
    [context] = [
        cast("dict[str, object]", event["payload"])
        for event in events
        if cast("dict[str, object]", event["payload"])["kind"] == "context_use"
    ]
    actual = cast("dict[str, str]", context["request"])
    assert json.loads(actual["text"]) == requests[1]


def test_committed_delete_preserves_later_history_failure(
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The native receipt and the failed enclosing call share one identity."""
    sdk, events = recorded
    memory = sdk.instrument(native_memory)
    error = OSError("controlled failure")

    def fail(*args: object, **kwargs: object) -> None:
        raise error

    with sdk.task():
        identity = memory.add("note", user_id="person", infer=False)["results"][
            0
        ]["id"]
        monkeypatch.setattr(memory.db, "add_history", fail)
        with pytest.raises(OSError) as caught:
            memory.delete(identity)
        assert caught.value is error
    sdk.finish()
    write, deletion, failure = [
        e
        for e in events
        if cast("dict[str, object]", e["payload"])["kind"]
        in {"mutation", "operation"}
    ]
    assert (
        write["operation_id"]
        != deletion["operation_id"]
        == failure["operation_id"]
    )
    assert deletion["run_id"] == failure["run_id"]
    assert failure["payload"] == {
        "kind": "operation",
        "name": "memory",
        "inputs": {"action": "delete"},
        "status": "failed",
        "output": {"status": "not_captured"},
    }
    assert memory.vector_store.get(identity) is None
