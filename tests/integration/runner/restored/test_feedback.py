"""Exercise feedback through the ordinary Benchmark Agent transport."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

from benchmarks.runner.restored.feedback import (
    FeedbackExchange,
    load_plan,
    run_feedback,
)

_PLAN = """{
  "policy": "completed_answer",
  "first_task": {"request_id":"first","operation":"task","task_id":"task-first",
                 "question":"First question","history_id":"workload","session_id":"earlier",
                 "reference_date":"2026-06-08"},
  "writeback_request_id": "feedback",
  "follow_up": {"request_id":"next","operation":"task","task_id":"task-next",
              "question":"Next question","history_id":"workload","session_id":"later",
              "reference_date":"2026-06-09"}
}
"""
_TRANSPORT = """
import sys

from benchmark_agent.protocol import IngestRequest, serve

stored = None

def handle(request):
    global stored
    if isinstance(request, IngestRequest):
        stored, = request.messages
        return {"added": 1}
    if request.question == "First question":
        return {"answer": "An exact reply with formatting.\\nSecond line."}
    assert stored is not None
    return {"answer": stored.content}

raise SystemExit(serve(sys.stdin.buffer, sys.stdout, handle))
"""


def test_completed_answer_enters_the_same_target_before_the_next_task(
    tmp_path: Path,
) -> None:
    """Write back only the actual answer, in order and under the original scope."""
    plan = tmp_path / "plan.json"
    plan.write_text(_PLAN, encoding="utf-8")
    exchanges: list[FeedbackExchange] = []
    asyncio.run(
        run_feedback(
            [sys.executable, "-c", _TRANSPORT],
            load_plan(plan),
            timeout=5,
            record_exchange=exchanges.append,
        )
    )

    assert [item.request["request_id"] for item in exchanges] == [
        "first",
        "feedback",
        "next",
    ]
    assert exchanges[1].request == {
        "request_id": "feedback",
        "operation": "ingest",
        "history_id": "workload",
        "session_id": "earlier",
        "reference_date": "2026-06-08",
        "messages": [
            {
                "role": "assistant",
                "content": "An exact reply with formatting.\nSecond line.",
            }
        ],
    }
    assert (
        exchanges[2].result
        == exchanges[0].result
        == {"answer": "An exact reply with formatting.\nSecond line."}
    )


@pytest.mark.parametrize("missing", ["first", "feedback"])
def test_missing_feedback_evidence_stops_before_the_next_request(
    tmp_path: Path, missing: str
) -> None:
    """Keep partial evidence and stop without issuing the follow-up."""
    plan = tmp_path / "plan.json"
    plan.write_text(_PLAN, encoding="utf-8")
    exchanges: list[FeedbackExchange] = []
    source = (
        _TRANSPORT.replace('return {"added": 1}', 'return {"added": 0}')
        if missing == "feedback"
        else _TRANSPORT.replace(
            'return {"answer": "An exact reply',
            'return {"other": "An exact reply',
        )
    )
    with pytest.raises(
        ValueError, match="actual completed answer|native write"
    ):
        asyncio.run(
            run_feedback(
                [sys.executable, "-c", source],
                load_plan(plan),
                timeout=5,
                record_exchange=exchanges.append,
            )
        )
    assert [item.request["request_id"] for item in exchanges] == (
        ["first", "feedback"] if missing == "feedback" else ["first"]
    )


def test_transport_success_without_follow_up_answer_does_not_qualify(
    tmp_path: Path,
) -> None:
    """Keep the observed reply without declaring successful task behavior."""
    plan = tmp_path / "plan.json"
    plan.write_text(_PLAN, encoding="utf-8")
    exchanges: list[FeedbackExchange] = []
    source = _TRANSPORT.replace(
        'return {"answer": stored.content}', 'return {"answer": ""}'
    )
    with pytest.raises(ValueError, match="actual completed answer"):
        asyncio.run(
            run_feedback(
                [sys.executable, "-c", source],
                load_plan(plan),
                timeout=5,
                record_exchange=exchanges.append,
            )
        )
    assert exchanges[-1].request["request_id"] == "next"
    assert exchanges[-1].result == {"answer": ""}


@pytest.mark.parametrize(
    "invalid", ["history_id", "request_id", "reference_date"]
)
def test_invalid_scope_or_identity_is_rejected_before_launch(
    tmp_path: Path, invalid: str
) -> None:
    """Reject mismatched history, reused correlation, and backwards time."""
    plan = tmp_path / "plan.json"
    data = json.loads(_PLAN)
    data["follow_up"][invalid] = {
        "history_id": "somewhere-else",
        "request_id": "feedback",
        "reference_date": "2026-06-07",
    }[invalid]
    plan.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError):
        load_plan(plan)
