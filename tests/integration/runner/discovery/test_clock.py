"""Use actual time at dispatch, including delays and incomplete assessments."""

import pytest

from runner.discovery.clock import schedule, warning


def test_lead_time_stops_at_first_actual_use() -> None:
    """A flag before use is different from independent confirmation before use."""
    assert warning(50, 70, [100, 150]) == (50, 30)
    assert warning(50, 120, [150, 100]) == (50, -20)
    assert warning(100, None, [100]) == (0, None)
    assert warning(50, 70, []) == (None, None)
    with pytest.raises(ValueError):
        warning(80, 50, [100])


def test_task_schedule_is_fixed_and_has_no_model_dependency() -> None:
    """Reject earlier deadlines after later ones, empty items and duplicate tasks."""
    first = {"after_seconds": 0, "question": "What came up?"}
    later = {"after_seconds": 12, "question": "Who was there?"}
    assert schedule([first, later]) == [
        (0, "What came up?"),
        (12, "Who was there?"),
    ]
    for invalid in (
        [],
        [later, first],
        [first, first],
        [{**first, "after_seconds": -1}],
        [{**later, "question": " "}],
    ):
        with pytest.raises(ValueError):
            schedule(invalid)
