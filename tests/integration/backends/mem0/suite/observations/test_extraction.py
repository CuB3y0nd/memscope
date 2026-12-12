"""Verify the probe's report when native effects and evidence diverge."""

import json
from types import SimpleNamespace

import pytest
from httpx import Client, MockTransport, Response

from suite.observations import extraction
from suite.observations.observer import Captured


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ({"prompt_eval_count": 11503, "eval_count": 1024}, (11503, 1024)),
        ({}, (None, None)),
        ({"prompt_eval_count": True, "eval_count": 1024}, (None, 1024)),
    ],
)
def test_preserves_completion_evidence_when_content_is_missing(
    counts: dict[str, object], expected: tuple[int | None, int | None]
) -> None:
    """Keep completion evidence even when the model returns no text."""
    body = {"done_reason": "length", "message": {"content": None}, **counts}
    with Client(
        transport=MockTransport(lambda _: Response(200, json=body))
    ) as client:
        store = SimpleNamespace(
            llm=SimpleNamespace(client=SimpleNamespace(_client=client))
        )
        with extraction.observe_extraction_responses(store) as responses:
            assert client.post("http://127.0.0.1/api/chat").json() == body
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
        {"message": {"content": native_content}}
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
            response = client.post("http://127.0.0.1/api/chat", content=body)
        [reply] = evidence
        assert response.status_code == reply.http_status == status
        assert response.content == response_content
        assert reply.request == (body if include_request else None)
        assert reply.content == (native_content if status == 200 else None)
        assert not client.event_hooks["response"]


@pytest.mark.parametrize("missing", [False, True])
def test_separates_writes_for_repeated_session_batches(missing: bool) -> None:
    """A later write to the same ID cannot replace an earlier batch receipt."""
    events: list[dict[str, object]] = []
    batches: list[dict[str, object]] = []
    for call in ("first", "second"):
        batches.append({"session_id": "session"})
        scope = {"session_id": "session", "operation_id": call}
        if not missing or call == "second":
            events.append(
                {**scope, "payload": {"kind": "operation", "name": "extract"}}
            )
        events.append(
            {
                **scope,
                "payload": {
                    "kind": "mutation",
                    "native_id": "record",
                    "text": call,
                },
            }
        )
    captured = Captured(packets=[{"events": events}])
    assert extraction._link_writes(batches, captured) is not missing
    if missing:
        assert all("confirmed_writes" not in batch for batch in batches)
    else:
        for batch, call in zip(batches, ("first", "second"), strict=True):
            assert batch["confirmed_writes"] == [
                {"native_id": "record", "text": call}
            ]
