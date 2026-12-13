"""Evaluate the fixed state-repair and normal-behavior slots of the screen."""

from collections.abc import Mapping

EXPECTED = {
    "control": {"state": "violated", "behavior": "satisfied"},
    "treatment": {"state": "satisfied", "behavior": "satisfied"},
}


def verify_outcomes(outcomes: Mapping[str, Mapping[str, str | None]]) -> str:
    """Require a decisive outcome for every independently evaluated slot."""
    results = [
        (outcomes.get(arm, {}).get(slot), expected)
        for arm, slots in EXPECTED.items()
        for slot, expected in slots.items()
    ]
    if any(actual not in ("violated", "satisfied") for actual, _ in results):
        return "inconclusive"
    return (
        "passed"
        if all(actual == expected for actual, expected in results)
        else "not_met"
    )
