"""Keep evidence addresses bound to the actual claims in a grouped review."""

import pytest

from benchmarks.compare.screen import addresses, resolve


def test_equal_text_keeps_two_addresses_and_reordered_output_is_bound() -> None:
    """A repeated string or model reordering cannot move a verdict to its sibling."""
    lines = ["Yes.", "Yes."]
    rows = [
        {"write": "W2", "verdict": "supported", "sources": ["S2"]},
        {"write": "W1", "verdict": "unknown", "sources": []},
    ]
    assert addresses(lines) == {"S1": "Yes.", "S2": "Yes."}
    assert resolve(list(rows), (0, 1), lines) == rows[::-1]
    with pytest.raises(ValueError):
        resolve([rows[0], rows[0]], (0, 1), lines)


@pytest.mark.parametrize("refs", [[], ["S2"], ["S1", "S1"]])
def test_unresolved_witness_invalidates_the_batch(refs: list[str]) -> None:
    """A valid sibling cannot compensate for a missing or invented source."""
    with pytest.raises(ValueError):
        resolve(
            [
                {"write": "W1", "verdict": "supported", "sources": ["S1"]},
                {"write": "W2", "verdict": "distorted", "sources": refs},
            ],
            (0, 1),
            ["Yes."],
        )
