"""Record the actual submission and preserve the unobserved calls."""

import json
from copy import copy
from threading import Event
from typing import TYPE_CHECKING, cast

import pytest
from httpx2 import Client as HttpClient
from httpx2 import MockTransport, Request, Response
from memscope import MemScope
from memscope.configuration import (
    Connection,
    Destination,
    ExecutionSource,
    Source,
)
from openai import OpenAI

if TYPE_CHECKING:
    from benchmark_agent.memory.store import Memory


from .provider import model_reply, openai_client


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
            json=model_reply(
                {
                    "role": "assistant",
                    "content": "Observed response",
                    "thinking": "private reasoning",
                }
            ),
        )

    with openai_client("http://127.0.0.1:8080/v1", send) as client:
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
            json=model_reply({"role": "assistant", "content": "reply"}),
        )

    def read(result: object) -> None:
        response_reads.append(result)

    monkeypatch.setattr("memscope.client.connect", connect)
    monkeypatch.setattr("memscope.instrumentation.openai_chat._response", read)
    sdk = MemScope()
    with openai_client("http://127.0.0.1:8080/v1", send) as model:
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
