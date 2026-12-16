"""A screen must account for every write even when their texts coincide."""

import pytest

from benchmarks.evaluators.fidelity.screen import decisions


def test_screen_cites_occurrences_and_preserves_uncertainty() -> None:
    """Equal text does not collapse write or speaker positions."""
    candidate = {"write": 2, "turns": [0, 3]}
    answer = {"suspects": [candidate], "unflagged": [0], "uncertain": [1]}
    result = decisions(answer, writes=3, turns=4)
    assert result == {0: (), 1: None, 2: (0, 3)}
    invalid: list[dict[str, object]] = [
        {"unflagged": []},
        {"unflagged": [0, 0]},
        {"unflagged": [0, 2]},
        {"uncertain": [3]},
        {"suspects": [candidate, candidate]},
        {"suspects": [{"write": 2, "turns": [0, 4]}]},
        {"suspects": [{"write": 2, "turns": [0, 0]}]},
        {"suspects": [{"write": 2, "turns": []}]},
    ]
    for change in invalid:
        with pytest.raises(ValueError):
            decisions({**answer, **change}, writes=3, turns=4)
