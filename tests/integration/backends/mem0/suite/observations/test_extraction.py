"""Verify the probe's report when native effects and evidence diverge."""

import json
from types import SimpleNamespace

import pytest
from httpx2 import Client, MockTransport, Response

from backends.mem0.suite.observations import extraction
from backends.mem0.suite.observations.observer import Captured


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
                    "change": "write",
                    "native_id": "record",
                    "text": call,
                },
            }
        )
    captured = Captured(packets=[{"events": events}])
    matched, unassigned = extraction._link_writes(batches, captured)
    assert matched is not missing
    assert [entry["operation_id"] for entry in unassigned] == (
        ["first", "second"] if missing else []
    )
    if missing:
        assert all("confirmed_writes" not in batch for batch in batches)
    else:
        for batch, call in zip(batches, ("first", "second"), strict=True):
            assert batch["confirmed_writes"] == [
                {"native_id": "record", "text": call}
            ]


def test_compares_the_submitted_prompt_with_original_batch() -> None:
    """Reject reordering and stale dates even with the right response count."""
    messages = [
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
    ]
    prompt = (
        "## New Messages\nuser: a\nassistant: b\n\n\n## Observation Date\n2025-04-20"
        "\n\n## Current Date\n2025-04-20\n\n# Output:"
    )
    body = json.dumps(
        {"messages": [{"role": "user", "content": prompt}]}
    ).encode()
    response = extraction.ExtractionResponse(200, request=body)
    frame: dict[str, object] = {
        "messages": messages,
        "reference_date": "2025-04-20",
    }
    assert extraction._compare_frame(frame, response) == {
        "messages_match": True,
        "dates_match": True,
    }
    messages.reverse()
    frame["reference_date"] = "2025-04-21"
    assert extraction._compare_frame(frame, response) == {
        "messages_match": False,
        "dates_match": False,
    }
