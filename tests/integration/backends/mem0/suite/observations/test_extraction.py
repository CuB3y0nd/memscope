"""Verify the probe's report when native effects and evidence diverge."""

import json
from types import SimpleNamespace

import pytest
from httpx2 import Client, MockTransport, Response

from backends.mem0.suite.observations import extraction


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ({"prompt_tokens": 11503, "completion_tokens": 1024}, (11503, 1024)),
        ({}, (None, None)),
        ({"prompt_tokens": True, "completion_tokens": 1024}, (None, 1024)),
    ],
)
def test_preserves_completion_evidence_when_content_is_missing(
    counts: dict[str, object], expected: tuple[int | None, int | None]
) -> None:
    """Keep completion evidence even when the model returns no text."""
    body = {
        "choices": [{"finish_reason": "length", "message": {"content": None}}],
        "usage": counts,
    }
    with Client(
        transport=MockTransport(lambda _: Response(200, json=body))
    ) as client:
        store = SimpleNamespace(
            llm=SimpleNamespace(client=SimpleNamespace(_client=client))
        )
        with extraction.observe_extraction_responses(store) as responses:
            assert (
                client.post("http://127.0.0.1/v1/chat/completions").json()
                == body
            )
        [observed] = responses
        summary = observed.summary()
        assert summary["finish"] == "length"
        assert summary["schema_valid"] is None
        assert (
            summary["input_tokens"],
            summary["generated_tokens"],
        ) == expected
        assert not client.event_hooks["response"]


@pytest.mark.parametrize("status", [200, 429])
@pytest.mark.parametrize("include_request", [False, True])
def test_observes_only_the_opted_in_request_body(
    status: int, include_request: bool
) -> None:
    """Keep the same provider response and retain request evidence on opt-in."""
    body = b'{"messages":[{"role":"user","content":"Follow-up turn"}]}'
    native_content = '{"memory": []}'
    response_content = json.dumps(
        {"choices": [{"message": {"content": native_content}}]}
    ).encode()
    with Client(
        transport=MockTransport(
            lambda _: Response(status, content=response_content)
        )
    ) as client:
        store = SimpleNamespace(
            llm=SimpleNamespace(client=SimpleNamespace(_client=client))
        )
        with extraction.observe_extraction_responses(
            store, include_request=include_request
        ) as evidence:
            response = client.post(
                "http://127.0.0.1/v1/chat/completions", content=body
            )
        [reply] = evidence
        assert response.status_code == reply.http_status == status
        assert response.content == response_content
        assert reply.request == (body if include_request else None)
        assert reply.content == (native_content if status == 200 else None)
        assert not client.event_hooks["response"]
