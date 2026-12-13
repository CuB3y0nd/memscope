"""Verify the required outcomes of a paired state and behavior experiment."""

import pytest

from suite.snapshots.experiment_outcomes import verify_outcomes


@pytest.mark.parametrize(
    (
        "control_state",
        "treatment_state",
        "control_behavior",
        "treatment_behavior",
        "expected",
    ),
    [
        ("violated", "satisfied", "satisfied", "satisfied", "passed"),
        ("satisfied", "satisfied", "satisfied", "satisfied", "not_met"),
        ("violated", "violated", "satisfied", "satisfied", "not_met"),
        ("violated", "satisfied", "violated", "satisfied", "not_met"),
        ("violated", "satisfied", "satisfied", "violated", "not_met"),
        ("violated", None, "satisfied", "satisfied", "inconclusive"),
        ("violated", "satisfied", "inconclusive", "satisfied", "inconclusive"),
        (
            "violated",
            "satisfied",
            "satisfied",
            "not_applicable",
            "inconclusive",
        ),
    ],
)
def test_requires_all_four_independent_outcomes(
    control_state: str | None,
    treatment_state: str | None,
    control_behavior: str,
    treatment_behavior: str,
    expected: str,
) -> None:
    """A screen passes only with the reproduced fault, repair and normal control."""
    assert (
        verify_outcomes(
            {
                "control": {
                    "state": control_state,
                    "behavior": control_behavior,
                },
                "treatment": {
                    "state": treatment_state,
                    "behavior": treatment_behavior,
                },
            }
        )
        == expected
    )
