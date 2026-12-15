"""Check the exact-record precondition used by the isolated state comparison."""

from hashlib import md5

import pytest
from qdrant_client.models import Record

from backends.mem0.suite.snapshots.replacement import (
    Replacement,
    require_fresh_dense_index,
)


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


@pytest.mark.parametrize("reused_vector", [False, True])
def test_checks_refreshed_native_index(reused_vector: bool) -> None:
    """The exact new body and valid metadata still require a refreshed vector."""
    content = "Former role"
    before = Record(id=1, vector=[0.1, 0.2], payload={"data": "Current role"})
    after = Record(
        id=1,
        vector=[0.1, 0.2] if reused_vector else [0.3, 0.4],
        payload={
            "data": content,
            "hash": md5(content.encode(), usedforsecurity=False).hexdigest(),
            "text_lemmatized": content,
        },
    )
    if reused_vector:
        with pytest.raises(
            ValueError, match="did not refresh its content index"
        ):
            require_fresh_dense_index(before, after, content)
    else:
        require_fresh_dense_index(before, after, content)
