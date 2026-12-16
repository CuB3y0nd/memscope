"""Check publication against actual model input, not an inferred hit."""

import json

import pytest
from benchmark_agent.model.prompt import MEMORY_PREFIX

from runner.probes.evidence import submitted_memory


def test_submission_requires_the_observed_request_and_response() -> None:
    """Disagreement between the mapping and the provider call blocks export."""

    def body(value: object) -> dict[str, str]:
        return {"status": "available", "text": json.dumps(value)}

    request = body(
        {
            "messages": [
                {"role": "user", "content": MEMORY_PREFIX + "A tentative plan"},
                {"role": "user", "content": "What came up?"},
            ]
        }
    )
    context: dict[str, object] = {
        "request": request,
        "response": body({"content": "A course."}),
        "memories": [
            {
                "injected": {"status": "available", "text": "A tentative plan"},
                "sources": [{"position": 0}],
            }
        ],
    }
    memory, _ = submitted_memory(context, "What came up?", "A course.")
    assert memory == {"position": 0, "text": "A tentative plan"}
    for discrepancy in (
        {"request": {"status": "unavailable"}},
        {
            "request": {
                **request,
                "text": request["text"].replace("user", "assistant", 1),
            }
        },
        {
            "request": {
                **request,
                "text": request["text"].replace(
                    "A tentative plan", "An unrelated note. A tentative plan"
                ),
            }
        },
        {
            "request": {
                **request,
                "text": request["text"].replace("tentative", "definite"),
            }
        },
        {"response": body({"content": "A different answer."})},
    ):
        with pytest.raises(ValueError):
            submitted_memory(
                {**context, **discrepancy}, "What came up?", "A course."
            )
    with pytest.raises(ValueError):
        submitted_memory(context, "Another question?", "A course.")
