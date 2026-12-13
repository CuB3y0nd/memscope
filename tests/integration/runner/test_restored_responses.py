"""Verify association of a finite workload's actual JSON Lines responses."""

import pytest

from runner.restored.responses import correlate, split_capture_completion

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
        FIRST + b'{"capture_completion":{"backend":null}}\n'
    )
    assert correlate(replies, ("first",)) == ({"answer": "Nine."},)
    assert completion == {"backend": None}


@pytest.mark.parametrize(
    "ending",
    [
        b"",
        b'{"capture_completion":{}}',
        b'{"capture_completion":null}\n',
        b'{"capture_completion":{"backend":null,"backend":{}}}\n',
        b'{"capture_completion":{"backend":"' + b"x" * 8192 + b'"}}\n',
    ],
)
def test_invalid_supervisor_ending_cannot_be_treated_as_capture(
    ending: bytes,
) -> None:
    """Reject missing, invalid, ambiguous and oversized supervisor frames."""
    with pytest.raises(ValueError):
        split_capture_completion(FIRST + ending)
