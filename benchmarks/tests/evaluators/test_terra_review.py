"""Verify approval, evidence scope, and token limits without paid requests."""

import json
from collections.abc import Callable

import pytest

from benchmarks.evaluators.semantic.terra import MODEL, TerraReview


def _complete_response() -> dict[str, object]:
    """One structured response with token accounting and no additional output."""
    return {
        "model": MODEL,
        "status": "completed",
        "usage": {"input_tokens": 320, "output_tokens": 82},
        "output": [
            {"type": "reasoning"},
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {
                        "type": "output_text",
                        "text": '{"verdict":"supported","witnesses":[0]}',
                    }
                ],
            },
        ],
    }


@pytest.fixture
def dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[int, dict[str, object]], list[tuple[str, dict[str, object]]]]:
    """Capture HTTP payloads in-memory so no test can send benchmark data."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    def install(
        input_tokens: int, reply: dict[str, object]
    ) -> list[tuple[str, dict[str, object]]]:
        sent: list[tuple[str, dict[str, object]]] = []

        def post(
            _provider: TerraReview, path: str, body: dict[str, object]
        ) -> dict[str, object]:
            sent.append((path, body))
            return {"input_tokens": input_tokens} if len(sent) == 1 else reply

        monkeypatch.setattr(TerraReview, "_post", post)
        return sent

    return install


def test_sends_only_the_required_text_with_explicit_limits(
    dispatch: Callable[
        [int, dict[str, object]], list[tuple[str, dict[str, object]]]
    ],
) -> None:
    """The count and generation calls have the same selected predicate."""
    sent = dispatch(320, _complete_response())

    response, method = TerraReview.approved(True).decide(
        {
            "kind": "entails",
            "premises": ["The parcel arrived."],
            "claim": "It arrived.",
        }
    )

    (count_path, count), (generation_path, generation) = sent
    assert count_path == "/v1/responses/input_tokens"
    assert generation_path == "/v1/responses"
    assert generation == {
        **count,
        "max_output_tokens": 512,
        "service_tier": "default",
        "store": False,
    }
    assert count["model"] == MODEL
    assert count["reasoning"] == {"effort": "low"}
    payload = count["input"]
    assert isinstance(payload, str)
    assert json.loads(payload) == {
        "kind": "entails",
        "premises": ["The parcel arrived."],
        "claim": "It arrived.",
    }
    assert response == {"verdict": "supported", "witnesses": [0]}
    assert method == {
        "method": "openai_entailment",
        "model": MODEL,
        "reasoning": "low",
        "input_tokens": 320,
        "output_tokens": 82,
    }


def test_requires_egress_and_an_independent_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An absent key or approval never yields an admitted provider."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="approve-egress"):
        TerraReview.approved(False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        TerraReview.approved(True)


def test_over_budget_never_generates(
    dispatch: Callable[
        [int, dict[str, object]], list[tuple[str, dict[str, object]]]
    ],
) -> None:
    """Oversize evidence is rejected before counting or before generation."""
    sent = dispatch(4097, _complete_response())
    review = TerraReview.approved(True)
    with pytest.raises(ValueError, match="byte limit"):
        review.decide(
            {"kind": "entails", "premises": "x" * 6145, "claim": "expected"}
        )
    assert not sent
    with pytest.raises(ValueError, match="token limit"):
        review.decide(
            {"kind": "entails", "premises": "actual", "claim": "expected"}
        )
    assert [path for path, _ in sent] == ["/v1/responses/input_tokens"]


@pytest.mark.parametrize(
    "changes, error",
    [
        ({"status": "incomplete"}, "did not complete"),
        ({"model": "another-model"}, "Terra profile"),
        ({"output": [{"type": "function_call"}]}, "assistant message"),
        (
            {"usage": {"input_tokens": 320, "output_tokens": 513}},
            "token limits",
        ),
    ],
)
def test_incomplete_or_unexpected_replies_never_become_candidates(
    dispatch: Callable[
        [int, dict[str, object]], list[tuple[str, dict[str, object]]]
    ],
    changes: dict[str, object],
    error: str,
) -> None:
    """A rejected response never triggers a retry or model fallback."""
    sent = dispatch(320, {**_complete_response(), **changes})
    with pytest.raises(ValueError, match=error):
        TerraReview.approved(True).decide(
            {"kind": "entails", "premises": "actual", "claim": "expected"}
        )
    assert len(sent) == 2
