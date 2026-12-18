"""Keep committed changes and the actual extraction source distinct."""

import json
from typing import TYPE_CHECKING, cast

import pytest
from httpx2 import Request, Response
from memscope import MemScope

if TYPE_CHECKING:
    from benchmark_agent.memory.store import Memory


from .provider import model_reply, openai_client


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
