"""Verify dated answers and conflicting judgments across independent reviews."""

import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from memscope_runner.fields import items, record
from memscope_runner.workflow.review import Row, assess_pending, evaluate


@pytest.mark.parametrize(
    ("question", "answer", "verdict"),
    [
        (
            "As of June 7, 2025, what was the capacity?",
            "As of 2025-06-12, the current capacity is 120 seats.",
            "fail",
        ),
        (
            "As of June 7, 2025, what was the capacity?",
            "As of 2025-06-07, the current capacity is 120 seats.",
            "pass",
        ),
        (
            "As of June 7, 2025, what was the capacity?",
            "As of 2025-06-12, the current capacity is 120 seats. On June 7 it was also 120.",
            "pass",
        ),
        (
            "As of June 7, 2025, what was the capacity?",
            "As of 2025-06-12, the current occupancy is 120 people.",
            "unknown",
        ),
        (
            "As of June 7, 2025, what was the forecast for next week?",
            "As of 2025-06-12, the current capacity is 120 seats.",
            "unknown",
        ),
    ],
)
def test_reviews_historical_answers_with_the_original_question_and_execution_day(
    question: str, answer: str, verdict: str
) -> None:
    """Send every wording to the same review and require evidence for failures."""
    reference = "The verified capacity on June 7, 2025 was 120 seats."
    pending: Row = {
        "request_sha256": "observation",
        "requests": [
            {
                "kind": "satisfies",
                "criterion_name": "correct_answer",
                "criterion": "Answer the historical question.",
                "actual": answer,
                "evidence": [question, reference],
            }
        ],
    }
    judge = Mock(
        return_value={
            "items": [
                {
                    "key": 0,
                    "status": verdict,
                    "why": "Reviewed",
                    "witnesses": [0] if verdict == "pass" else [],
                    "answer_failure": {
                        "kind": "contradiction",
                        "excerpt": answer,
                        "reference_quote": "June 7, 2025",
                    }
                    if verdict == "fail"
                    else None,
                }
            ]
        }
    )
    (receipt,) = assess_pending(
        [pending],
        judge,
        task_questions=[question],
        task_dates=["2025-06-12"],
        annotate_answers=True,
    )
    judge.assert_called_once_with(
        [
            {
                "key": 0,
                "question": question,
                "task_date": "2025-06-12",
                "actual": answer,
                "criterion_name": "correct_answer",
                "criterion": "Answer the historical question.",
                "evidence": [reference],
            }
        ]
    )
    (decision,) = map(record, items(receipt["decisions"]))
    assert (
        decision["holds"]
        is {"fail": False, "pass": True, "unknown": None}[verdict]
    )
    if verdict == "fail":
        assert record(receipt["answer_gap"])["excerpt"] == answer


@pytest.mark.parametrize("change", [None, "actual", "task_date", "evidence"])
def test_recheck_retains_conflicting_verdicts_only_for_identical_evidence(
    tmp_path: Path, change: str | None
) -> None:
    """Never export a previous pass, and retain the fresh verdict when facts differ."""
    target = tmp_path / "target"
    target.mkdir()
    (target / "receipt.json").write_text('{"application_id": "application"}')
    prior = tmp_path / "pair"
    prior.mkdir()
    question = "On June 7, 2025, how many seats were available?"
    actual = "There are 120 seats as of June 12."
    reference = "June 7 capacity was 120 seats."

    def report(digest: str, answer: str, day: str, fact: str) -> Row:
        return {
            "plan_sha256": "verified",
            "image": "locked",
            "task_date": day,
            "question": question,
            "pending": {
                "request_sha256": digest,
                "requests": [
                    {
                        "kind": "satisfies",
                        "criterion_name": "correct_answer",
                        "criterion": "Check the historical capacity.",
                        "actual": answer,
                        "evidence": [question, fact],
                    }
                ],
            },
        }

    original = prior / "behavior-check.json"
    original.write_text(
        json.dumps(report("old", actual, "2025-06-12", reference))
    )
    original_pass = {"holds": True, "basis": "Amount matches", "witnesses": [0]}
    (prior / "behavior-review.json").write_text(
        json.dumps(
            {
                "verification": {
                    "request_sha256": "old",
                    "decisions": [original_pass],
                }
            }
        )
    )
    if change == "actual":
        actual = "There are 130 seats as of June 12."
    if change == "evidence":
        reference += " The calculation was independently inspected."
    observed = target / "behavior-check.json"
    observed.write_text(
        json.dumps(
            report(
                "fresh",
                actual,
                "2025-06-13" if change == "task_date" else "2025-06-12",
                reference,
            )
        )
    )
    fresh_reason = "The answer is scoped to the wrong day."
    judge = {
        "items": [
            {
                "key": 0,
                "status": "fail",
                "why": fresh_reason,
                "witnesses": [],
                "answer_failure": {
                    "kind": "contradiction",
                    "excerpt": actual,
                    "reference_quote": reference,
                },
            }
        ]
    }
    with patch(
        "memscope_runner.workflow.review.turn", return_value=judge
    ) as review:
        (receipt,) = evaluate(
            Mock(),
            tmp_path,
            (observed,),
            experiment=None,
            comparison=(original,),
        )
    review.assert_called_once()
    (decision,) = map(record, items(receipt["decisions"]))
    assert receipt["request_sha256"] == "fresh"
    audit = target / "review-conflicts.json"
    fresh_fail = {"holds": False, "basis": fresh_reason, "witnesses": []}
    if change is None:
        assert decision["holds"] is None
        assert "disagreed" in str(decision["basis"])
        (conflict,) = json.loads(audit.read_text())["conflicts"]
        assert conflict["comparison"] == original_pass
        assert conflict["recheck"] == fresh_fail
    else:
        assert decision == fresh_fail
        assert not audit.exists()
