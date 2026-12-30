"""Verify that a replay review binds to its exact pending predicate."""

import json
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest

from benchmarks.repair.review import persist_review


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


def test_forwards_a_scoped_state_failure_to_core(tmp_path: Path) -> None:
    """Carry scoped citations through the same receipt stream as the verdict."""
    destination = tmp_path / "review.json"
    binary = tmp_path / "memscope"
    verification = {
        "request_sha256": "frozen",
        "decisions": [
            {
                "holds": False,
                "witnesses": [],
                "basis": "The notice restricts the exception to one day.",
                "state_failure": {
                    "source_quote": "one day",
                    "observed_quote": None,
                    "original_quote": None,
                },
            }
        ],
    }
    with patch("benchmarks.repair.review.settle") as settle:
        persist_review(
            binary,
            {"job_id": "job", "status": "pending"},
            {"job_id": "job", "request_sha256": "frozen"},
            destination,
            BytesIO(json.dumps(verification).encode()),
        )
    settle.assert_called_once_with(
        binary, "job", verification, destination, database=None
    )
