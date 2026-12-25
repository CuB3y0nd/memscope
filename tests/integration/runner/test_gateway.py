"""Exercise admission and accounting with a local OpenAI-compatible stand-in for llama.cpp."""

import json
from contextlib import suppress
from threading import Event, Thread

import httpx
import pytest

from benchmarks.runner.gateway import answer_gateway
from runner.fixture.provider import (
    PendingResponse,
    answer_profile,
    embedding_profile,
    provider,
)

MODEL = "test-answer"
ANSWER = answer_profile(MODEL)


def _request() -> dict[str, object]:
    return {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "Answer the inventory question."},
            {"role": "user", "content": "What is the label?"},
        ],
        "store": False,
        **ANSWER["options"],
    }


def test_only_sends_and_accounts_for_one_approved_request() -> None:
    """Deny out-of-profile requests before they count against the allowance."""
    with (
        provider(MODEL) as (port, posted),
        answer_gateway(port, ANSWER) as capability,
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(capability.address)),
        ) as client,
    ):
        body = _request()
        assert client.post("/models/load", json=body).status_code == 403
        assert (
            client.post(
                "/v1/chat/completions", json={**body, "model": "other"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/chat/completions", json={**body, "max_tokens": 9999}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/chat/completions", json={**body, "store": True}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/chat/completions",
                json={**body, "response_format": {"type": "object"}},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/chat/completions",
                json={**body, "tools": [{"type": "function"}]},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/chat/completions", content=b'{"model":"x","model":"y"}'
            ).status_code
            == 400
        )
        assert not posted
        assert not capability.usage
        assert (
            client.post(
                "/v1/chat/completions",
                json=body,
                headers={"Authorization": "not-forwarded"},
            ).status_code
            == 200
        )
        assert client.post("/v1/chat/completions", json=body).status_code == 429
    assert not capability.address.exists()
    assert [json.loads(item) for item in posted] == [body]
    assert len(capability.usage) == 1
    assert capability.usage[0].model == MODEL
    assert capability.usage[0].submitted_at is not None
    assert capability.usage[0].completed
    assert capability.usage[0].cached_input_tokens == 4
    assert capability.usage[0].provider_status == 200
    assert capability.usage[0].input_tokens == 10
    assert capability.usage[0].output_tokens == 3


def test_provider_failure_consumes_the_reservation() -> None:
    """Keep the failed request in usage and reject unreserved retries."""
    with (
        provider(MODEL, 503) as (port, posted),
        answer_gateway(port, ANSWER) as capability,
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(capability.address)),
        ) as client,
    ):
        assert (
            client.post("/v1/chat/completions", json=_request()).status_code
            == 502
        )
        assert (
            client.post("/v1/chat/completions", json=_request()).status_code
            == 429
        )
    assert not capability.address.exists()
    assert len(posted) == len(capability.usage) == 1
    assert capability.usage[0].provider_status == 503
    assert not capability.usage[0].completed
    assert (
        capability.usage[0].input_tokens
        is capability.usage[0].output_tokens
        is None
    )


def test_rejects_a_changed_provider_model() -> None:
    """Reject a digest mismatch before exposing the execution capability."""
    with (
        provider(MODEL) as (port, posted),
        pytest.raises(ValueError, match="hash"),
        answer_gateway(port, {**ANSWER, "sha256": "b" * 64}),
    ):
        pytest.fail("Mismatched provider exposed an execution capability")
    assert not posted


@pytest.mark.parametrize(
    "signal_deadline", [False, True], ids=["context exit", "deadline signal"]
)
def test_teardown_interrupts_a_provider_call_already_in_flight(
    signal_deadline: bool,
) -> None:
    """Close the host capability and leave counts unknown after a local stop."""
    pending = PendingResponse()
    stopped = Event()
    with provider(MODEL, pending=pending) as (port, posted):
        with answer_gateway(port, ANSWER) as capability:

            def call() -> None:
                with (
                    httpx.Client(
                        base_url="http://runner",
                        transport=httpx.HTTPTransport(
                            uds=str(capability.address)
                        ),
                        timeout=6,
                    ) as client,
                    suppress(httpx.TransportError),
                ):
                    client.post("/v1/chat/completions", json=_request())
                stopped.set()

            client = Thread(target=call)
            client.start()
            assert pending.received.wait(timeout=2)
            if signal_deadline:
                capability.interrupt()
                assert pending.disconnected.wait(timeout=1)
                assert capability.address.is_socket()
        assert stopped.wait(timeout=1)
        assert pending.disconnected.wait(timeout=1)
        assert not capability.address.exists()
        assert len(posted) == len(capability.usage) == 1
        assert capability.usage[0].provider_status is None
        assert (
            capability.usage[0].input_tokens
            is capability.usage[0].output_tokens
            is None
        )
        client.join(timeout=1)
        assert not client.is_alive()


def test_truncated_provider_reply_retains_status_without_token_counts() -> None:
    """Require the framed reply even when the received prefix parses as JSON."""
    with (
        provider(MODEL, truncate_reply=True) as (port, posted),
        answer_gateway(port, ANSWER) as capability,
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(capability.address)),
        ) as client,
    ):
        assert (
            client.post("/v1/chat/completions", json=_request()).status_code
            == 502
        )
        assert (
            client.post("/v1/chat/completions", json=_request()).status_code
            == 429
        )
    assert len(posted) == len(capability.usage) == 1
    (usage,) = capability.usage
    assert usage.provider_status == 200
    assert not usage.completed
    assert usage.cached_input_tokens is None
    assert usage.input_tokens is usage.output_tokens is None


def test_embedding_grant_accepts_only_the_frozen_query_once() -> None:
    """The isolated attempt can embed its approved query and cannot embed other text."""
    from benchmarks.runner.gateway import EmbeddingGrant

    embedding = EmbeddingGrant(
        embedding_profile("test-embedding"), "Approved question"
    )
    allowed = {
        "model": embedding.profile["name"],
        "input": [embedding.query],
        "encoding_format": "float",
        "dimensions": 3,
    }
    with (
        provider(MODEL, embedding_model=embedding.profile["name"]) as (
            port,
            posted,
        ),
        answer_gateway(port, ANSWER, embedding=embedding) as capability,
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(capability.address)),
        ) as client,
    ):
        assert (
            client.post(
                "/v1/embeddings", json={**allowed, "input": "other"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/embeddings", json={**allowed, "encoding_format": "base64"}
            ).status_code
            == 403
        )
        assert client.post("/v1/embeddings", json=allowed).status_code == 200
        assert client.post("/v1/embeddings", json=allowed).status_code == 429
        assert (
            client.post("/v1/chat/completions", json=_request()).status_code
            == 200
        )
    assert [json.loads(body) for body in posted] == [allowed, _request()]
    embedded, answered = capability.usage
    assert embedded.model == embedding.profile["name"]
    assert embedded.completed and embedded.cached_input_tokens is None
    assert answered.model == MODEL and answered.completed


@pytest.mark.parametrize("values", [[0.1], [0.1, 10**400, 0.3]])
def test_embedding_grant_rejects_an_invalid_provider_vector(
    values: list[float | int],
) -> None:
    """Malformed dimension or coordinate remains a failed, spent embedding."""
    from benchmarks.runner.gateway import EmbeddingGrant

    grant = EmbeddingGrant(embedding_profile("test-embedding"), "Question")
    with (
        provider(
            MODEL,
            embedding_model=grant.profile["name"],
            embedding_values=values,
        ) as (port, posted),
        answer_gateway(port, ANSWER, embedding=grant) as capability,
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(capability.address)),
        ) as client,
    ):
        body = {
            "model": grant.profile["name"],
            "input": [grant.query],
            "encoding_format": "float",
            "dimensions": 3,
        }
        assert client.post("/v1/embeddings", json=body).status_code == 502
        assert client.post("/v1/embeddings", json=body).status_code == 429
    assert len(posted) == len(capability.usage) == 1


@pytest.mark.parametrize("reference_date", [None, "2024-06-01"])
def test_reserves_each_frozen_task_once_and_denies_another_question(
    reference_date: str | None,
) -> None:
    """Bind the exact dated model input when the raw retrieval query is unchanged."""
    questions = ("What is the label?", "Which original record remains?")
    model_questions = (
        questions
        if reference_date is None
        else tuple(
            f"Business reference date: {reference_date}\n{question}"
            for question in questions
        )
    )
    with (
        provider(MODEL) as (port, posted),
        answer_gateway(
            port, ANSWER, questions=questions, model_questions=model_questions
        ) as capability,
        httpx.Client(
            base_url="http://runner",
            transport=httpx.HTTPTransport(uds=str(capability.address)),
        ) as client,
    ):
        unapproved = ["What did we never approve?"]
        if reference_date is not None:
            unapproved.extend(questions)
        for question in (*unapproved, *model_questions):
            body = {
                **_request(),
                "messages": [
                    {
                        "role": "system",
                        "content": "Answer the inventory question.",
                    },
                    {"role": "user", "content": question},
                ],
            }
            assert client.post(
                "/v1/chat/completions", json=body
            ).status_code == (200 if question in model_questions else 403)
        assert client.post("/v1/chat/completions", json=body).status_code == 429
    assert [
        json.loads(entry)["messages"][-1]["content"] for entry in posted
    ] == list(model_questions)
    assert len(capability.usage) == 2
