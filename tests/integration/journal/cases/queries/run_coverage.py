"""Verify bounded, run-scoped capture coverage through HTTP and MCP."""

import uuid
from urllib.parse import urlencode

from fixtures.task_capture import (
    RUN_REPORT_LIMIT,
    capture_report,
    record_task_starts,
    run_report,
)
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)
from transport.mcp import inspect_request, rpc


def coverage(run_id: str, through: str | None = None) -> WireObject:
    """Compare task coverage through both authorized transports."""
    path = f"runs/{EXECUTION_SOURCE}/{run_id}"
    reference: WireObject = {"kind": "run", "run_id": run_id}
    if through is not None:
        path += f"?{urlencode({'through': through})}"
        reference["through"] = through
    http = request(path, token=READ_TOKEN)
    outcome = rpc("tools/call", inspect_request(reference))["result"]
    assert outcome["isError"] is False
    assert outcome["structuredContent"]["coverage"] == http["coverage"]
    result: WireObject = http["coverage"]
    return result


def verify_task_coverage() -> None:
    """Keep sibling and unscoped reports out of a task's evidence."""
    run_id, sibling_id, producer, epoch = (str(uuid.uuid4()) for _ in range(4))
    session_id = "coverage-session"
    record_task_starts(session_id=session_id, run_ids=(run_id, sibling_id))

    baseline = coverage(run_id)
    assert baseline["sources"] == [
        {
            "source_id": source,
            "status": "unknown",
            "gaps": [],
            "truncated": False,
        }
        for source in (SOURCE_ID, EXECUTION_SOURCE)
    ]
    request(f"runs/{SOURCE_ID}/{run_id}", 404, token=READ_TOKEN)

    definite = capture_report(
        producer, epoch, 0, "queue_full", session_id=session_id, run_id=run_id
    )
    sibling = capture_report(
        producer,
        epoch,
        1,
        "queue_full",
        session_id=session_id,
        run_id=sibling_id,
    )
    wrong_session = capture_report(
        producer,
        epoch,
        2,
        "queue_full",
        session_id="unrelated-session",
        run_id=run_id,
    )
    session_only = capture_report(
        producer, epoch, 3, "queue_full", session_id=session_id
    )
    run_only = capture_report(producer, epoch, 4, "queue_full", run_id=run_id)
    unscoped = capture_report(producer, epoch, 5, "queue_full")
    request(
        "events",
        token=INGEST_TOKEN,
        gaps=[
            definite,
            sibling,
            wrong_session,
            session_only,
            run_only,
            unscoped,
        ],
    )
    acknowledgement = capture_report(
        producer,
        epoch,
        0,
        "acknowledgement_unconfirmed",
        session_id=session_id,
        run_id=run_id,
    )
    request("events", token=EXECUTION_TOKEN, gaps=[acknowledgement])

    historical = coverage(run_id, baseline["through"])
    assert historical == baseline, (
        "A fixed Journal position exposed reports committed later."
    )

    current = coverage(run_id)
    backend, execution = current["sources"]
    backend_position = str(int(baseline["through"]) + 1)
    execution_position = str(int(baseline["through"]) + 7)
    assert current["through"] == execution_position
    assert backend == {
        "source_id": SOURCE_ID,
        "status": "partial",
        "gaps": [
            {"position": backend_position, "report": run_report(definite)}
        ],
        "truncated": False,
    }
    assert execution == {
        "source_id": EXECUTION_SOURCE,
        "status": "unknown",
        "gaps": [
            {
                "position": execution_position,
                "report": run_report(acknowledgement),
            }
        ],
        "truncated": False,
    }
    archive = request(f"sources/{EXECUTION_SOURCE}/coverage", token=READ_TOKEN)
    assert archive["gaps"][0] == {
        "position": execution_position,
        "report": acknowledgement,
    }
    assert [
        entry["report"] for entry in coverage(sibling_id)["sources"][0]["gaps"]
    ] == [run_report(sibling)]

    # The older definite loss still affects status after all its details age out.
    newer = [
        capture_report(
            producer,
            epoch,
            sequence,
            "acknowledgement_unconfirmed",
            session_id=session_id,
            run_id=run_id,
        )
        for sequence in range(10, 10 + RUN_REPORT_LIMIT + 1)
    ]
    request("events", token=INGEST_TOKEN, gaps=newer)
    capped = coverage(run_id)["sources"][0]
    assert capped["status"] == "partial" and capped["truncated"] is True
    assert [item["report"] for item in capped["gaps"]] == [
        run_report(report) for report in reversed(newer[1:])
    ]
    assert coverage(run_id, backend_position)["sources"] == [
        backend,
        baseline["sources"][1],
    ]
    print(
        "Run coverage passed: transport parity, task isolation, receipt uncertainty, and bounded reports."
    )


if __name__ == "__main__":
    verify_task_coverage()
