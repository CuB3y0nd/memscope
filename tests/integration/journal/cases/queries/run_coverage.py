"""Verify bounded, run-scoped capture coverage through HTTP and MCP."""

import json
import uuid

from fixtures.task_capture import (
    RUN_REPORT_LIMIT,
    capture_report,
    record_task_starts,
    run_report,
)
from transport.http import (
    EXECUTION_SOURCE,
    EXECUTION_TOKEN,
    FIXTURE,
    INGEST_TOKEN,
    READ_TOKEN,
    SOURCE_ID,
    WireObject,
    request,
)
from transport.mcp import read_run


def coverage(run_id: str, through: str | None = None) -> WireObject:
    """Compare task coverage through both authorized transports."""
    http, _ = read_run(run_id, through)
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


def verify_sequence_scope_conflicts() -> None:
    """Refuse competing positive scopes for one source-local capture slot."""
    run_id, sibling_id, producer, epoch = (str(uuid.uuid4()) for _ in range(4))
    session_id = "sequence-scope"
    record_task_starts(session_id=session_id, run_ids=(run_id, sibling_id))
    original = json.loads(FIXTURE.read_text())["events"][0]
    original["payload"].pop("native_write")

    def observation(sequence: int, run: str) -> WireObject:
        """Reuse the original write shape with an independent stream slot."""
        return {
            **original,
            "event_id": str(uuid.uuid4()),
            "operation_id": str(uuid.uuid4()),
            "producer_id": producer,
            "producer_epoch": epoch,
            "run_id": run,
            "session_id": session_id,
            "sequence": str(sequence),
        }

    def report(sequence: int, run: str, *, epoch_id: str = epoch) -> WireObject:
        """Report an uncertain receipt with a definite task declaration."""
        return capture_report(
            producer,
            epoch_id,
            sequence,
            "acknowledgement_unconfirmed",
            session_id=session_id,
            run_id=run,
        )

    request("events", token=INGEST_TOKEN, events=[observation(0, run_id)])
    before = coverage(run_id)
    sibling_before = coverage(sibling_id)
    request("events", 409, token=INGEST_TOKEN, gaps=[report(0, sibling_id)])
    wrong_session = {**report(0, run_id), "session_id": "different-session"}
    request("events", 409, token=INGEST_TOKEN, gaps=[wrong_session])
    assert coverage(run_id) == before
    assert coverage(sibling_id) == sibling_before

    compatible = report(0, run_id)
    request("events", token=INGEST_TOKEN, gaps=[compatible])
    assert [
        item["report"] for item in coverage(run_id)["sources"][0]["gaps"]
    ] == [run_report(compatible)]
    assert coverage(run_id, before["through"]) == before

    pending = {**report(1, run_id), "last_sequence": "2"}
    request("events", token=INGEST_TOKEN, gaps=[pending])
    through_pending = coverage(run_id)
    request("events", 409, token=INGEST_TOKEN, gaps=[report(2, sibling_id)])
    request(
        "events", 409, token=INGEST_TOKEN, events=[observation(2, sibling_id)]
    )
    assert coverage(run_id) == through_pending
    request("events", token=INGEST_TOKEN, events=[observation(2, run_id)])
    unknown = report(2, run_id)
    del unknown["run_id"]
    request("events", token=INGEST_TOKEN, gaps=[unknown])

    restarted = report(2, sibling_id, epoch_id=str(uuid.uuid4()))
    request("events", token=INGEST_TOKEN, gaps=[restarted])
    assert [
        item["report"] for item in coverage(sibling_id)["sources"][0]["gaps"]
    ] == [run_report(restarted)]
    print(
        "Sequence scope passed: known-scope conflicts, historical reads, and independent epochs."
    )


if __name__ == "__main__":
    verify_task_coverage()
    verify_sequence_scope_conflicts()
