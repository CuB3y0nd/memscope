"""Verify association of a finite workload's actual JSON Lines responses."""

import pytest

from benchmarks.runner.restored.responses import (
    correlate,
    split_capture_completion,
)

FIRST = (
    b'{"request_id":"first","status":"completed","result":{"answer":"Nine."}}\n'
)
SECOND = b'{"request_id":"second","status":"completed","result":{"answer":"Nine."}}\n'


def test_ordered_responses_retain_their_business_results() -> None:
    """The same output can belong to two requests through distinct IDs."""
    assert correlate(FIRST + SECOND, ("first", "second")) == (
        {"answer": "Nine."},
        {"answer": "Nine."},
    )


@pytest.mark.parametrize(
    "output",
    [
        FIRST,
        FIRST + FIRST,
        SECOND + FIRST,
        FIRST + SECOND + SECOND,
        FIRST + SECOND.rstrip(b"\n"),
        FIRST
        + b'{"request_id":"elsewhere","status":"failed","error":"native error"}\n',
        FIRST
        + SECOND.replace(b'"second"', b'"elsewhere","request_id":"second"'),
        FIRST + SECOND.replace(b'"Nine."', b"NaN"),
    ],
)
def test_unassociated_response_cannot_qualify_a_workload(output: bytes) -> None:
    """Reject missing, duplicate, substituted, malformed and extra responses."""
    with pytest.raises(ValueError):
        correlate(output, ("first", "second"))


def test_runner_keeps_shutdown_reports_separate_from_task_replies() -> None:
    """The ordinary request correlation stays independent of producer reports."""
    replies, completion = split_capture_completion(
        FIRST
        + b'{"capture_completion":{"reports":{"backend":null},"issue":null}}\n',
        1,
    )
    assert correlate(replies, ("first",)) == ({"answer": "Nine."},)
    assert completion == {"reports": {"backend": None}, "issue": None}


@pytest.mark.parametrize(
    ("ending", "issue"),
    [
        (b"", "missing_frame"),
        (b'{"capture_completion":{}}', "invalid_frame"),
        (b'{"capture_completion":null}\n', "invalid_frame"),
        (
            b'{"capture_completion":{"reports":{"backend":null,"backend":{}},"issue":null}}\n',
            "invalid_frame",
        ),
        (
            b'{"capture_completion":{"backend":"' + b"x" * 8192 + b'"}}\n',
            "invalid_frame",
        ),
    ],
)
def test_invalid_supervisor_ending_preserves_the_business_reply(
    ending: bytes,
    issue: str,
) -> None:
    """Reject missing, invalid, ambiguous and oversized supervisor frames."""
    replies, completion = split_capture_completion(FIRST + ending, 1)
    assert correlate(replies, ("first",)) == ({"answer": "Nine."},)
    assert completion == {"reports": {}, "issue": issue}


def test_duplicate_task_reply_cannot_be_mistaken_for_capture() -> None:
    """Keep the ordinary duplicate response rejection with the supervisor enabled."""
    replies, _ = split_capture_completion(FIRST + FIRST, 1)
    with pytest.raises(ValueError):
        correlate(replies, ("first",))
