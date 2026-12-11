"""Create task evidence and delivery reports through the real ingest route."""

import uuid
from collections.abc import Sequence

from transport.http import EXECUTION_TOKEN, WireObject, request

RUN_REPORT_LIMIT = 8


def record_task_starts(*, session_id: str, run_ids: Sequence[str]) -> None:
    """Commit actual task starts that each bind a run to the given session."""
    request(
        "events",
        token=EXECUTION_TOKEN,
        events=[
            {
                "event_id": str(uuid.uuid4()),
                "session_id": session_id,
                "run_id": run_id,
                "payload": {
                    "kind": "task_started",
                    "input": {"status": "not_captured"},
                },
            }
            for run_id in run_ids
        ],
    )


def capture_report(
    producer_id: str,
    producer_epoch: str,
    sequence: int,
    reason: str,
    *,
    session_id: str | None = None,
    run_id: str | None = None,
) -> WireObject:
    """Build a producer report for one sequence, with scope when observed."""
    report = {
        "gap_id": str(uuid.uuid4()),
        "producer_id": producer_id,
        "producer_epoch": producer_epoch,
        "first_sequence": str(sequence),
        "last_sequence": str(sequence),
        "reason": reason,
    }
    if session_id is not None:
        report["session_id"] = session_id
    if run_id is not None:
        report["run_id"] = run_id
    return report


def run_report(report: WireObject) -> WireObject:
    """Expect delivery details without scope repeated from the enclosing run."""
    return {
        field: value
        for field, value in report.items()
        if field not in {"session_id", "run_id"}
    }
