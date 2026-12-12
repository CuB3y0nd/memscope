"""Verify association of a finite workload's actual JSON Lines responses."""

import pytest

from runner.restored.responses import correlate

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
