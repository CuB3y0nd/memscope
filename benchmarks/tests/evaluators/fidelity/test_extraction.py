"""Check the independent schema assessment for a raw extraction response."""

import json

import pytest

from benchmarks.evaluators.fidelity.extraction import extraction_count


def test_counts_empty_and_nonempty_responses() -> None:
    """Treat a complete empty response as valid and count well-formed records."""
    assert extraction_count('{"memory": []}') == 0
    assert (
        extraction_count(
            json.dumps(
                {
                    "memory": [
                        {"id": "0", "text": "A fact", "attributed_to": "user"},
                        {
                            "id": "1",
                            "text": "A recommendation",
                            "attributed_to": "assistant",
                            "linked_memory_ids": ["0"],
                        },
                    ]
                }
            )
        )
        == 2
    )


@pytest.mark.parametrize(
    "content",
    [
        "",
        '{"memory": [',
        '```json\n{"memory": []}\n```',
        '{"memory": {}}',
        '{"memory": [], "memory": []}',
        '{"memory": [{"id": "0", "text": "Fact", "attributed- to": "user"}]}',
        '{"memory": [{"id": "1", "text": "Fact", "attributed_to": "user"}]}',
        '{"memory": [{"id": "0", "text": null, "attributed_to": "user"}]}',
        '{"memory": [{"id": "0", "text": "Fact", "attributed_to": "system"}]}',
        '{"memory": [{"id": "0", "text": "Fact", "attributed_to": "user", "linked_memory_ids": [1]}]}',
    ],
)
def test_rejects_content_outside_the_extraction_contract(content: str) -> None:
    """Reject invalid response shapes even when native writes might succeed."""
    assert extraction_count(content) is None
