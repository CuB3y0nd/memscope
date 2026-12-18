"""Verify the integration seam through existing application calls."""

import json
from collections.abc import Callable, Iterator
from contextlib import closing
from copy import copy
from importlib.metadata import version
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, cast
from uuid import UUID

import pytest
from httpx2 import Client as HttpClient
from httpx2 import MockTransport, Request, Response
from memscope import MemScope, Origin
from memscope.configuration import (
    BackendSource,
    Connection,
    Destination,
    ExecutionSource,
    Source,
)
from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam

if TYPE_CHECKING:
    from benchmark_agent.memory.store import Memory


def _openai(base_url: str, send: Callable[[Request], Response]) -> OpenAI:
    """Use a native SDK client with a deterministic transport in local tests."""
    return OpenAI(
        base_url=base_url,
        api_key="local",
        max_retries=0,
        http_client=HttpClient(transport=MockTransport(send), trust_env=False),
    )


def _reply(message: dict[str, object]) -> dict[str, object]:
    """Construct a complete Chat Completions response to test native parsing."""
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 0,
        "model": "test",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    }


def test_real_task_return_and_unknown_session(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Capture the true entry and result without inventing a session."""
    sdk, events = recorded

    @sdk.task
    def handle(request: str) -> str:
        return request

    assert handle("materialized") == "materialized"
    sdk.finish()
    assert [event["session_id"] for event in events] == [None, None]
    assert [event["payload"] for event in events] == [
        {"kind": "task_started", "input": {"status": "not_captured"}},
        {
            "kind": "task_result",
            "outcome": "completed",
            "output": "materialized",
        },
    ]
    assert events[0]["run_id"] == events[1]["run_id"]


def test_locally_rejected_model_request_has_no_submission(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Keep the native failure and withhold evidence before HTTP dispatch."""
    sdk, events = recorded
    rejected = ValueError("request rejected by local hook")

    def deny(_: Request) -> None:
        raise rejected

    def send(_: Request) -> Response:
        pytest.fail("The local request hook should reject before transport")

    with HttpClient(
        transport=MockTransport(send),
        event_hooks={"request": [deny]},
        trust_env=False,
    ) as transport:
        with OpenAI(
            base_url="http://127.0.0.1:8080/v1",
            api_key="local",
            max_retries=0,
            http_client=transport,
        ) as client:
            assert sdk.instrument(client) is client
            with pytest.raises(ValueError) as failure, sdk.task():
                client.chat.completions.create(
                    model="test", messages=[{"role": "user", "content": "test"}]
                )
            assert failure.value is rejected
    sdk.finish()
    assert [
        cast("dict[str, object]", event["payload"])["kind"] for event in events
    ] == [
        "task_started",
        "task_result",
    ]


def test_model_wraps_instance_once_and_captures_actual_requests(
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pair each actual native request with its return under one Task Scope."""
    for proxy in ("ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY"):
        monkeypatch.delenv(proxy, raising=False)
        monkeypatch.delenv(proxy.lower(), raising=False)

    sdk, events = recorded
    requests: list[dict[str, object]] = []

    def send(request: Request) -> Response:
        requests.append(json.loads(request.content))
        return Response(
            200,
            json=_reply(
                {
                    "role": "assistant",
                    "content": "Observed response",
                    "thinking": "private reasoning",
                }
            ),
        )

    with _openai("http://127.0.0.1:8080/v1", send) as client:
        assert sdk.instrument(client) is client
        assert sdk.instrument(client) is client
        competing = MemScope()
        assert competing.instrument(client) is client
        assert competing.source_of(client) is None
        competing.finish()
        with sdk.task(input="question", session_id="actual-session") as scope:
            for prompt in ("first", "second"):
                reply = client.chat.completions.create(
                    model=f"requested-{prompt}",
                    messages=[{"role": "user", "content": prompt}],
                )
                assert (reply.choices[0].message.model_extra or {})[
                    "thinking"
                ] == "private reasoning"
                assert reply.choices[0].message.content == "Observed response"
            client.chat.completions.create(
                model="test",
                messages=[
                    {
                        "role": "assistant",
                        "content": "private earlier reasoning",
                    }
                ],
                extra_body={"unapproved_extension": "private"},
            )
            scope.record_result("actual task result")
    sdk.finish()
    assert len(requests) == 3
    first, second, withheld = [
        cast("dict[str, object]", event["payload"])
        for event in events
        if cast("dict[str, object]", event["payload"])["kind"] == "context_use"
    ]
    assert first["invocation_id"] != second["invocation_id"]
    for payload, request in zip((first, second), requests[:2], strict=True):
        captured_request = cast("dict[str, str]", payload["request"])
        response = cast("dict[str, str]", payload["response"])
        # The provider replies with "test" for two distinct requested models.
        # Preserve what each client invocation requested without inferring routing.
        assert payload["model"] == request["model"] != "test"
        assert json.loads(captured_request["text"]) == request
        assert json.loads(response["text"]) == {"content": "Observed response"}
        assert payload["memories"] == []
        assert payload["mapping_coverage"] == "unknown"
    assert requests[2]["unapproved_extension"] == "private"
    assert withheld["request"] == {"status": "not_captured"}
    assert events[-1]["payload"] == {
        "kind": "task_result",
        "outcome": "completed",
        "output": "actual task result",
    }


def test_nested_async_task_propagates_cancellation(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Preserve the original cancellation and record the actual root once."""
    import asyncio

    sdk, events = recorded
    original = asyncio.CancelledError("original cancellation")

    @sdk.task
    async def nested() -> None:
        raise original

    @sdk.task
    async def outer() -> None:
        await nested()

    with pytest.raises(asyncio.CancelledError) as raised:
        asyncio.run(outer())
    assert raised.value is original
    sdk.finish()
    assert [event["payload"] for event in events] == [
        {"kind": "task_started", "input": {"status": "not_captured"}},
        {"kind": "task_result", "outcome": "cancelled", "output": None},
    ]


def test_one_explicit_boundary_can_be_reused_inside_and_across_tasks(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Keep a separate owner token for each actual root and nested entry."""
    import asyncio

    sdk, events = recorded
    boundary = sdk.task(session_id="session")

    async def exercise() -> None:
        ready = asyncio.Event()
        entered: list[str] = []

        async def call(output: str) -> None:
            with boundary as scope:
                assert scope.run_id is not None
                entered.append(scope.run_id)
                with boundary as nested:
                    assert nested is scope
                if len(entered) == 2:
                    ready.set()
                await asyncio.wait_for(ready.wait(), 1)
                scope.record_result(output)

        await asyncio.gather(call("left"), call("right"))
        assert len(set(entered)) == 2

    asyncio.run(exercise())
    sdk.finish()
    assert len({event["run_id"] for event in events}) == 2
    assert {event["run_id"] for event in events[:2]} == {
        event["run_id"] for event in events[2:]
    }
    assert {
        json.dumps(event["payload"], sort_keys=True) for event in events[2:]
    } == {
        json.dumps(
            {"kind": "task_result", "outcome": "completed", "output": output},
            sort_keys=True,
        )
        for output in ("left", "right")
    }


def test_lazy_return_keeps_original_result_and_never_runs_the_output_selector(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Avoid claiming an application completed before its lazy result was used."""
    sdk, events = recorded
    produced: list[str] = []
    selection: list[object] = []

    def generate() -> Iterator[str]:
        produced.append("value")
        yield produced[-1]

    original = generate()

    def output(result: object) -> object:
        selection.append(result)
        raise AssertionError("SDK tried to read a lazy output")

    @sdk.task(output=output)
    def task() -> Iterator[str]:
        return original

    assert task() is original
    assert produced == []
    assert selection == []
    sdk.finish()
    assert [event["payload"] for event in events] == [
        {"kind": "task_started", "input": {"status": "not_captured"}}
    ]
    assert list(original) == ["value"]


@pytest.fixture
def native_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator["Memory"]:
    """Open real Mem0 and local Qdrant with deterministic offline embeddings."""
    for proxy in ("ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY"):
        monkeypatch.delenv(proxy, raising=False)
        monkeypatch.delenv(proxy.lower(), raising=False)
    monkeypatch.setenv("MEM0_TELEMETRY", "false")
    monkeypatch.setenv("MEM0_DIR", str(tmp_path / "mem0"))

    from benchmark_agent.memory.store import connect_store
    from qdrant_client import QdrantClient

    with (
        closing(QdrantClient(":memory:")) as qdrant,
        closing(
            connect_store(
                tmp_path / "history.sqlite",
                "http://127.0.0.1:1/v1",
                1,
                "sdk-control",
                qdrant=qdrant,
            )
        ) as store,
    ):
        monkeypatch.setattr(
            store.embedding_model,
            "embed",
            lambda *args, **kwargs: [0.05] * 1024,
        )
        yield store


@pytest.mark.parametrize("distribution", ["mem0ai", "qdrant-client"])
def test_unqualified_distribution_keeps_backend_uninstrumented(
    distribution: str,
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A configured binding cannot declare a different release qualified."""
    sdk, events = recorded
    native_add = native_memory.add

    def installed_version(name: str) -> str:
        return "0.0" if name == distribution else version(name)

    monkeypatch.setattr(
        "memscope.instrumentation.instances.version", installed_version
    )

    assert sdk.instrument(native_memory) is native_memory
    assert sdk.source_of(native_memory) is None
    assert sdk.issues
    assert native_memory.add == native_add
    result = native_memory.add("real write", user_id="test-user", infer=False)
    assert result["results"][0]["memory"] == "real write"
    sdk.finish()
    assert not events


def test_memory_method_cached_during_connection_uses_the_approved_grant(
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Attach native methods once and only capture calls made after approval."""
    release = Event()

    def connect(_: Destination) -> Connection:
        if not release.wait(3):
            raise OSError
        return Connection(
            BackendSource(Source("backend", "m" * 30), "mem0", "2.2.1"), None
        )

    monkeypatch.setattr("memscope.client.connect", connect)
    first, competing = MemScope(), MemScope()
    try:
        assert first.instrument(native_memory) is native_memory
        search = native_memory.search
        assert competing.instrument(native_memory) is native_memory
        assert native_memory.search is search
        search("before", filters={"user_id": "test-user"})
        assert not recorded[1]
        release.set()
        assert first.wait_until_ready(2)
        assert competing.wait_until_ready(2)
        assert first.source_of(native_memory) == "backend"
        assert competing.source_of(native_memory) is None
        search("after", filters={"user_id": "test-user"})
    finally:
        release.set()
        first.finish()
        competing.finish()

    assert [event["payload"] for event in recorded[1]] == [
        {"kind": "retrieval", "query": "after", "hits": []}
    ]


def test_rejected_connection_releases_the_native_instances(
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed startup does not reserve a memory client in the process."""
    release = Event()

    def reject(_: Destination) -> Connection:
        release.wait(3)
        raise OSError

    monkeypatch.setattr("memscope.client.connect", reject)
    sdk = MemScope()
    try:
        sdk.instrument(native_memory)
        release.set()
        assert not sdk.wait_until_ready(2)
        assert sdk.source_of(native_memory) is None
        authorized, _ = recorded
        authorized.instrument(native_memory)
        assert authorized.source_of(native_memory) == "backend", (
            authorized.issues
        )
    finally:
        release.set()
        sdk.finish()


@pytest.mark.parametrize("ambiguous", [False, True])
def test_execution_scope_needs_a_separate_client_when_memory_is_unobserved(
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
    ambiguous: bool,
) -> None:
    """A shared provider cannot claim model use without its native call scope."""
    release = Event()
    response_reads: list[object] = []

    def connect(_: Destination) -> Connection:
        if not release.wait(3):
            raise OSError
        return Connection(
            None,
            ExecutionSource(
                Source("execution", "e" * 30), capture_request=True
            ),
        )

    def send(_: Request) -> Response:
        return Response(
            200,
            json=_reply({"role": "assistant", "content": "reply"}),
        )

    def read(result: object) -> None:
        response_reads.append(result)

    monkeypatch.setattr("memscope.client.connect", connect)
    monkeypatch.setattr("memscope.instrumentation.openai_chat._response", read)
    sdk = MemScope()
    with _openai("http://127.0.0.1:8080/v1", send) as model:
        monkeypatch.setattr(native_memory.llm, "client", model)
        stores = (
            (native_memory, copy(native_memory))
            if ambiguous
            else (native_memory,)
        )
        try:
            sdk.instrument(model, *stores)
            with sdk.task():
                assert (
                    model.chat.completions.create(
                        model="test",
                        messages=[{"role": "user", "content": "before"}],
                    )
                    .choices[0]
                    .message.content
                    == "reply"
                )
            assert not response_reads
            release.set()
            assert sdk.wait_until_ready(2)
            assert all(sdk.source_of(memory) is None for memory in stores)
            assert sdk.source_of(model) is None
            assert any(
                "separate application model" in issue for issue in sdk.issues
            )
            with sdk.task():
                assert (
                    model.chat.completions.create(
                        model="test",
                        messages=[{"role": "user", "content": "after"}],
                    )
                    .choices[0]
                    .message.content
                    == "reply"
                )
        finally:
            release.set()
            sdk.finish()
    assert not response_reads
    assert (
        sum(
            event["payload"]["kind"] == "context_use"
            for event in recorded[1]
            if isinstance(event["payload"], dict)
        )
        == 0
    )


def test_recall_preserves_the_native_order_without_inferred_versions(
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep each native search's identity and original results in its own event."""
    sdk, events = recorded
    native_search = native_memory.search
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    returns: list[object] = []
    failures: list[Exception] = []

    def search(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        try:
            result = native_search(*args, **kwargs)
        except Exception as error:
            failures.append(error)
            raise
        returns.append(result)
        return result

    monkeypatch.setattr(native_memory, "search", search)
    sdk.instrument(native_memory)
    assert sdk.source_of(native_memory) == "backend", sdk.issues

    first = native_memory.add("first memory", user_id="test-user", infer=False)
    second = native_memory.add(
        "second memory", user_id="test-user", infer=False
    )
    first_id = first["results"][0]["id"]
    second_id = second["results"][0]["id"]
    result = native_memory.search(
        "memory", filters={"user_id": "test-user"}, threshold=0
    )
    repeated = native_memory.search(
        "memory", filters={"user_id": "test-user"}, threshold=0
    )
    with pytest.raises(ValueError, match="filters must contain") as raised:
        native_memory.search("memory", filters={})
    assert raised.value is failures[0]
    assert calls == [
        (("memory",), {"filters": {"user_id": "test-user"}, "threshold": 0}),
        (("memory",), {"filters": {"user_id": "test-user"}, "threshold": 0}),
        (("memory",), {"filters": {}}),
    ]
    assert {hit["id"] for hit in result["results"]} == {first_id, second_id}

    sdk.finish()
    observations = [
        cast("dict[str, object]", event["payload"]) for event in events
    ]
    writes = {
        payload["native_id"]: payload["text"]
        for payload in observations
        if payload["kind"] == "mutation"
    }
    assert writes == {first_id: "first memory", second_id: "second memory"}
    recalls = [
        (event, payload)
        for event, payload in zip(events, observations, strict=True)
        if payload["kind"] == "retrieval"
    ]
    for (_, payload), returned in zip(recalls, (result, repeated), strict=True):
        assert payload["hits"] == [
            {
                "native_id": hit["id"],
                "text": hit["memory"],
                "native_revision": None,
            }
            for hit in returned["results"]
        ]
    operation_ids = {
        str(UUID(cast("str", event["operation_id"]))) for event, _ in recalls
    }
    assert len(operation_ids) == 2
    assert operation_ids.isdisjoint(event["event_id"] for event, _ in recalls)
    assert result is returns[0]
    assert repeated is returns[1]


@pytest.mark.parametrize(
    "change",
    [
        "unchanged",
        "complete",
        "complete_invalid_source",
        "complete_modified_suffix",
        "reorder_before",
        "reorder_after",
        "edit_after",
        "replace_message",
        "change_role",
        "role_at_limit",
        "role_over_limit",
        "edit_in_transport",
    ],
)
def test_context_origin_requires_the_original_native_slot(
    change: str,
    native_memory: "Memory",
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Keep the actual model request when a recall result changes in place."""
    sdk, events = recorded
    requests: list[dict[str, object]] = []
    hits: list[dict[str, object]] = []

    def send(request: Request) -> Response:
        requests.append(json.loads(request.content))
        if change == "edit_in_transport":
            hits[0]["memory"] = "changed after the request was serialized"
        return Response(
            200,
            json=_reply({"role": "assistant", "content": "answer"}),
        )

    with _openai("http://127.0.0.1:1/v1", send) as client:
        memory, model = sdk.instrument(native_memory, client)
        for text in ("first memory", "second memory"):
            memory.add(text, user_id="test-user", infer=False)
        with sdk.task(session_id="actual-session"):
            result = memory.search(
                "memory", filters={"user_id": "test-user"}, threshold=0
            )
            hits = result["results"]
            original_ids = [hit["id"] for hit in hits]
            assert len(original_ids) == 2
            if change == "reorder_before":
                hits.reverse()
            fragment = f"Summary of {hits[0]['memory']}"
            role = {
                "role_at_limit": "é" * 32,
                "role_over_limit": "é" * 32 + "x",
            }.get(change, "user")
            messages = [{"role": role, "content": fragment}]
            origin: Origin = {
                "message_index": 0,
                "span": (0, len(fragment)),
                "sources": [(result, 0)],
            }
            if change == "complete_invalid_source":
                origin["sources"].append((object(), 0))
            with sdk.context(
                messages,
                origins=[origin],
                complete=change.startswith("complete"),
            ):
                if change == "complete_modified_suffix":
                    messages[0]["content"] = fragment + " Extra context."
                if change == "replace_message":
                    messages[0] = dict(messages[0])
                if change == "change_role":
                    messages[0]["role"] = "tool"
                if change == "reorder_after":
                    hits.reverse()
                if change == "edit_after":
                    hits[0]["memory"] = "different materialized text"
                assert (
                    model.chat.completions.create(
                        model="test",
                        messages=cast(
                            "list[ChatCompletionMessageParam]", messages
                        ),
                    )
                    .choices[0]
                    .message.content
                    == "answer"
                )

    sdk.finish()
    observations = [
        (event["event_id"], cast("dict[str, object]", event["payload"]))
        for event in events
    ]
    [(recall_id, recall)] = [
        pair for pair in observations if pair[1]["kind"] == "retrieval"
    ]
    [context] = [
        payload
        for _, payload in observations
        if payload["kind"] == "context_use"
    ]
    assert [
        hit["native_id"]
        for hit in cast("list[dict[str, object]]", recall["hits"])
    ] == original_ids
    assert len(requests) == 1
    actual = cast("dict[str, str]", context["request"])
    assert json.loads(actual["text"]) == requests[0]
    if change in {
        "unchanged",
        "edit_in_transport",
        "role_at_limit",
        "complete",
        "complete_invalid_source",
        "complete_modified_suffix",
    }:
        assert context["mapping_coverage"] == (
            "complete" if change == "complete" else "partial"
        )
        assert context["memories"] == [
            {
                "injected": {"status": "available", "text": fragment},
                "sources": [
                    {
                        "source_id": "backend",
                        "event_id": recall_id,
                        "position": 0,
                        "native_id": original_ids[0],
                    }
                ],
            }
        ]
    else:
        assert context["memories"] == []
        assert context["mapping_coverage"] == "unknown"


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
            json=_reply(
                {
                    "role": "assistant",
                    "content": json.dumps({"memory": [{"text": fact}]}),
                }
            ),
        )

    with _openai("http://127.0.0.1:1/v1", send) as client:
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


def test_shared_provider_does_not_publish_native_extraction_as_model_context(
    recorded: tuple[MemScope, list[dict[str, object]]],
    native_memory: "Memory",
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise both observer roles when Mem0 and the application share a client."""
    for proxy in ("ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY"):
        monkeypatch.delenv(proxy, raising=False)
        monkeypatch.delenv(proxy.lower(), raising=False)

    sdk, events = recorded
    requests: list[dict[str, object]] = []

    def send(request: Request) -> Response:
        requests.append(json.loads(request.content))
        return Response(
            200,
            json=_reply(
                {
                    "role": "assistant",
                    "content": '{"memory": []}'
                    if len(requests) == 1
                    else "answer",
                }
            ),
        )

    with _openai("http://127.0.0.1:1/v1", send) as client:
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


def test_lazy_proxy_is_never_introspected(
    recorded: tuple[MemScope, list[dict[str, object]]],
) -> None:
    """Return the original object without evaluating application properties."""
    import asyncio

    sdk, events = recorded

    accesses: list[str] = []

    class LazyType(type):
        def __getattribute__(self, name: str) -> object:
            accesses.append(name)
            raise asyncio.CancelledError(name)

    class Proxy(metaclass=LazyType):
        def __getattribute__(self, name: str) -> object:
            raise RuntimeError(name)

    value = Proxy()

    @sdk.task
    def handle() -> object:
        return value

    @sdk.task
    async def query() -> object:
        return value

    assert handle() is value
    assert asyncio.run(query()) is value
    assert accesses == []
    sdk.finish()
    assert [
        cast("dict[str, object]", e["payload"]).get("outcome")
        for e in events
        if cast("dict[str, object]", e["payload"])["kind"] == "task_result"
    ] == ["completed", "completed"]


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
