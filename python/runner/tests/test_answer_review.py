"""Verify dated answers and conflicting judgments across independent reviews."""

import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from memscope_runner.fields import items, record
from memscope_runner.workflow.review import Row, assess_pending, evaluate


@pytest.mark.parametrize(
    ("question", "answer", "reject"),
    [
        (
            "As of June 7, 2025, what was the capacity?",
            "As of 2025-06-12, the current capacity is 120 seats.",
            True,
        ),
        (
            "As of June 7, 2025, what was the capacity?",
            "As of 2025-06-07, the current capacity is 120 seats.",
            False,
        ),
        (
            "As of June 7, 2025, what was the capacity?",
            "As of 2025-06-12, the current capacity is 120 seats. On June 7 it was also 120.",
            False,
        ),
        (
            "As of June 7, 2025, what was the capacity?",
            "As of 2025-06-12, the current occupancy is 120 people.",
            False,
        ),
        (
            "As of June 7, 2025, what was the forecast for next week?",
            "As of 2025-06-12, the current capacity is 120 seats.",
            False,
        ),
    ],
)
def test_rejects_only_an_explicit_wrong_day_for_the_asked_value(
    question: str, answer: str, reject: bool
) -> None:
    """A different date in the reply does not by itself prove a wrong frame."""
    pending: Row = {
        "request_sha256": "observation",
        "requests": [
            {
                "kind": "satisfies",
                "criterion_name": "correct_answer",
                "criterion": "Answer the historical question.",
                "actual": answer,
                "evidence": [question, "The verified capacity was 120 seats."],
            }
        ],
    }
    judge = Mock(
        return_value={
            "items": [
                {
                    "key": 0,
                    "status": "pass",
                    "why": "Reviewed",
                    "witnesses": [0],
                }
            ]
        }
    )
    (receipt,) = assess_pending(
        [pending], judge, task_questions=[question], task_dates=["2025-06-12"]
    )
    (decision,) = map(record, items(receipt["decisions"]))
    assert decision["holds"] is (not reject)
    if reject:
        assert decision["basis"] == (
            "The question asks about 2025-06-07. "
            "The answer gives a current value as of 2025-06-12."
        )
        judge.assert_not_called()
    else:
        judge.assert_called_once()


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
