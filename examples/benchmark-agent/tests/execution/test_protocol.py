"""Exercise the finite Target's normal request and response transport."""

import json
from io import BytesIO, StringIO

import pytest
from benchmark_agent.protocol import IngestRequest, Request, TaskRequest, serve


def task(request_id: str) -> dict[str, object]:
    """Return one valid application task frame for the test."""
    return {
        "request_id": request_id,
        "operation": "task",
        "session_id": "session",
        "history_id": "history",
        "task_id": "question",
        "question": "What was planned?",
        "reference_date": "2025-03-09",
    }


def run_requests(
    *frames: dict[str, object],
) -> tuple[int, list[object], list[Request]]:
    """Drive the supported line protocol with one stateful handler."""
    received: list[Request] = []

    def handle(request: Request) -> dict[str, object]:
        received.append(request)
        return {"position": len(received)}

    source = BytesIO(
        b"".join((json.dumps(frame) + "\n").encode() for frame in frames)
    )
    output = StringIO()
    status = serve(source, output, handle)
    return (
        status,
        [json.loads(line) for line in output.getvalue().splitlines()],
        received,
    )


def test_two_ordered_requests_preserve_correlation_and_application_state() -> (
    None
):
    """Send the same input twice with distinct Worker-assigned identities."""
    status, responses, received = run_requests(task("first"), task("second"))
    assert status == 0
    assert responses == [
        {
            "request_id": "first",
            "status": "completed",
            "result": {"position": 1},
        },
        {
            "request_id": "second",
            "status": "completed",
            "result": {"position": 2},
        },
    ]
    assert all(isinstance(request, TaskRequest) for request in received)
    assert received[0].reference_date is not None
    assert received[0].reference_date.isoformat() == "2025-03-09"


def test_ingest_preserves_original_role_text_and_time() -> None:
    """Pass provenance-bearing input without rewriting it in the transport."""
    status, _, received = run_requests(
        {
            "request_id": "first",
            "operation": "ingest",
            "session_id": "session",
            "history_id": "history",
            "messages": [
                {
                    "role": "assistant",
                    "content": "I'll arrive tomorrow.",
                    "original_time": "2025-03-08T14:37:36-05:00",
                }
            ],
            "reference_date": "2025-03-08",
        }
    )
    assert status == 0
    [request] = received
    assert isinstance(request, IngestRequest)
    assert request.messages[0].role == "assistant"
    assert request.messages[0].original_time == "2025-03-08T14:37:36-05:00"


def test_duplicate_correlation_is_rejected_before_the_next_business_call() -> (
    None
):
    """An attempt never silently repeats a previously seen transport request."""
    status, responses, received = run_requests(task("first"), task("first"))
    assert status == 1
    assert len(received) == 1
    assert responses[-1] == {
        "request_id": "first",
        "status": "failed",
        "error": "Request ID was already used in this process",
    }


def test_a_frame_with_unknown_fields_never_reaches_application() -> None:
    """Close the attempt if the normal application contract is invalid."""
    invalid = {**task("broken"), "hidden_labels": []}
    status, responses, received = run_requests(invalid, task("later"))
    assert status == 1
    assert received == []
    assert responses == [
        {
            "request_id": "broken",
            "status": "failed",
            "error": "Unexpected fields for task request",
        }
    ]


@pytest.mark.parametrize(
    "line",
    [
        b'{"request_id":"partial"}',
        b'{"request_id":"first","request_id":"second"}\n',
        b" " * (1024 * 1024) + b"{}\n",
    ],
)
def test_ambiguous_or_unbounded_frames_cannot_dispatch(line: bytes) -> None:
    """Avoid attempting a reply using an identity from an invalid frame."""
    output = StringIO()

    def handle(_request: Request) -> dict[str, object]:
        pytest.fail("Invalid framing reached the application")

    assert serve(BytesIO(line), output, handle) == 1
    assert output.getvalue() == ""


def test_native_failure_stops_the_same_attempt() -> None:
    """Leave a later task unexecuted after an earlier business failure."""
    called: list[str] = []

    def handle(request: Request) -> dict[str, object]:
        called.append(request.request_id)
        raise RuntimeError("Partial operation")

    output = StringIO()
    source = BytesIO(
        (
            (
                json.dumps(task("first"))
                + "\n"
                + json.dumps(task("later"))
                + "\n"
            ).encode()
        )
    )
    assert serve(source, output, handle) == 1
    assert called == ["first"]
    assert json.loads(output.getvalue()) == {
        "request_id": "first",
        "status": "failed",
        "error": "Application operation failed (RuntimeError)",
    }
