"""Verify that a replay review binds to its exact pending predicate."""

from io import BytesIO
from pathlib import Path

import pytest

from benchmarks.evaluators.review import persist_review


@pytest.mark.parametrize(
    ("line", "error"),
    [
        (b"", "one bounded JSON line"),
        (b'{"request_sha256":"other","decisions":[]}', "does not match"),
        (
            b'{"request_sha256":"frozen","decisions":[],"decisions":[]}',
            "duplicate fields",
        ),
        (
            b'{"request_sha256":"frozen","decisions":[{"holds":true}]}',
            "requires explicit holds, witnesses, and basis",
        ),
    ],
)
def test_denies_invalid_reviews_before_calling_core(
    tmp_path: Path, line: bytes, error: str
) -> None:
    """Keep malformed or stale reviewer data out of the owner entry point."""
    destination = tmp_path / "review.json"
    with pytest.raises(ValueError, match=error):
        persist_review(
            tmp_path / "memscope",
            {"job_id": "job", "status": "pending"},
            {"job_id": "job", "request_sha256": "frozen"},
            destination,
            BytesIO(line),
        )
    assert not destination.exists()
