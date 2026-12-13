"""Check the exact-record precondition used by the isolated state comparison."""

import pytest

from suite.snapshots.replacement import Replacement


def test_only_the_approved_record_can_change() -> None:
    """Keep legitimate history even when it has the same text as the target."""
    intervention = Replacement("record-a", "Current role", "Former role")
    before = {"record-a": "Current role", "record-b": "Current role"}
    assert intervention.expected_after(before) == {
        "record-a": "Former role",
        "record-b": "Current role",
    }
    assert before["record-a"] == "Current role"


@pytest.mark.parametrize(
    "records",
    [{}, {"record-a": "Already changed"}, {"record-b": "Current role"}],
)
def test_rejects_an_unmatched_precondition(records: dict[str, str]) -> None:
    """Require the approved native identity and exact previous content."""
    intervention = Replacement("record-a", "Current role", "Former role")
    with pytest.raises(ValueError, match="approved previous content"):
        intervention.expected_after(records)
