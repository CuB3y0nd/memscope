"""Protect review boundaries, anonymous answer binding and source positions."""

import json
from collections.abc import Callable
from pathlib import Path
from threading import Event
from unittest.mock import ANY, Mock, patch

import pytest
from memscope_runner.workflow import Row, Stopped, coordinator, subscription
from memscope_runner.workflow.planning import Plan
from memscope_runner.workflow.review import assess
from memscope_runner.workflow.screening import (
    PendingWrite,
    judgments,
    packet,
    schema,
)


def test_blind_review_preserves_bindings_and_requires_real_citations(
    tmp_path: Path,
) -> None:
    """Share a decision only for identical evidence and keep local bindings private."""
    reports = []
    for index, actual in enumerate(("one", "two", "one")):
        path = tmp_path / f"{index}.json"
        request = {
            "kind": "satisfies",
            "criterion": "Exactly one",
            "actual": [actual],
            "evidence": "record",
        }
        path.write_text(
            json.dumps(
                {
                    "pending": {
                        "request_sha256": str(index),
                        "requests": [request],
                    }
                }
            )
        )
        reports.append(path)

    def judge(rows: list[Row]) -> Row:
        assert len(rows) == 2 and "request_sha256" not in json.dumps(rows)
        return {
            "items": [
                {
                    "key": row["key"],
                    "status": "pass" if row["actual"] == ["one"] else "fail",
                    "why": "Count verified",
                    "witnesses": [0] if row["actual"] == ["one"] else [],
                }
                for row in reversed(rows)
            ]
        }

    result = assess(tuple(reports), judge)
    assert [item["request_sha256"] for item in result] == ["0", "1", "2"]
    assert (
        result[0]["decisions"]
        == result[2]["decisions"]
        != result[1]["decisions"]
    )
    with pytest.raises(ValueError, match="citation"):
        assess(
            tuple(reports),
            lambda _: {
                "items": [
                    {
                        "key": 0,
                        "status": "pass",
                        "witnesses": [1],
                        "why": "Bad citation",
                    }
                ]
            },
        )


def test_original_slots_survive_batching_and_ambiguous_quotes() -> None:
    """Citations remain local even when two writes share one source group."""
    slots = (
        "Recent:\n[]",
        "New Messages:\nuser: I may travel.",
        "Observation Date:\n2026-06-05",
    )
    write = PendingWrite(
        "job", "digest", {}, "The user is travelling.", slots, False
    )
    other = PendingWrite(
        "next", "next-digest", {}, "Travel is possible.", slots, False
    )
    batch = [write, other]
    assert packet("question", batch)["groups"] == [
        {
            "sources": {1: slots[1]},
            "observed_on": "2026-06-05",
            "writes": {"w0": write.claim, "w1": other.claim},
        }
    ]
    assert schema(batch)["required"] == ["w0", "w1"]
    good: Row = {"faithful": [1]}
    abstain: Row = {"unknown": "Insufficient evidence"}

    for bad in (
        {"w1": good},
        {"w0": good, "w1": good, "w2": abstain},
        {"w0": good | abstain, "w1": good},
    ):
        with pytest.raises(ValueError):
            judgments(bad, {0, 1})
    changed = {
        "distorted": {
            "slot": 1,
            "headline": "Travel confirmed",
            "reason": "The plan is tentative.",
            "source_quote": "may travel",
            "memory_quote": "is travelling",
        }
    }
    decision = judgments({"w1": good, "w0": changed}, {0, 1})
    assert write.verification(decision[0])["publication"] == {
        "reason": "Travel confirmed\nThe plan is tentative.",
        "write_excerpt": "is travelling",
        "source_excerpt": {"slot": 1, "text": "may travel"},
    }
    assert other.verification(decision[1])["decisions"] == [
        {
            "holds": True,
            "basis": "The reviewer found support in the cited input.",
            "witnesses": [1],
        }
    ]
    for doubtful in (
        decision[1] | {"slots": [2]},
        decision[0] | {"slot": 2, "source_quote": "2026-06-05"},
        decision[0] | {"slot": 0},
        decision[0] | {"memory_quote": "unknown"},
        decision[0] | {"source_quote": "travel", "memory_quote": "travel"},
    ):
        result = write.verification(doubtful)
        assert "publication" not in result and '"holds": null' in json.dumps(
            result
        )


def test_a_frozen_pair_needs_independent_support_and_distinct_questions() -> (
    None
):
    """Reopening a plan cannot turn a failed or incomplete review into permission."""
    decision: Row = {
        "neutral": True,
        "independent_control": True,
        "supported": True,
        "basis": "Two separate facts.",
        "state_reference": "A hold remains active.",
        "affected_expectation": "Report the hold.",
        "normal_expectation": "One item.",
    }
    pair: Row = {
        "affected_task": "What is the status?",
        "normal_task": "How many items?",
    }
    source = "One item is on hold."
    assert Plan({}, source, pair, decision).proposal == pair
    for key in decision:
        with pytest.raises(Stopped):
            Plan(
                {},
                source,
                pair,
                decision
                | {key: False if isinstance(decision[key], bool) else " "},
            )
    with pytest.raises(Stopped):
        Plan(
            {},
            source,
            pair | {"normal_task": " WHAT IS THE STATUS? "},
            decision,
        )


@pytest.mark.parametrize("aborted", [True, False])
def test_only_a_completed_capture_can_release_proposals(
    tmp_path: Path, aborted: bool
) -> None:
    """An accepted proposal cannot wait forever after the Target fails."""
    done, cancel = Event(), Event()
    done.set()
    owner = Mock()
    write = Mock(spec=PendingWrite)
    queue = [{"check_id": "approved"}]

    def drain(
        notify: Callable[[PendingWrite, Row], None], *, cancel: Event
    ) -> int:
        if not queue:
            return 0
        notify(write, dict(queue.pop()))
        return 1

    def review(*_: object) -> object:
        if aborted:
            cancel.set()
        finding = {"id": "approved", "revision": "1"}
        (tmp_path / "finding-approved" / "finding.json").write_text(
            json.dumps(finding)
        )
        return Mock(spec=Plan)

    with (
        patch.object(coordinator, "Screening") as screen,
        patch.object(coordinator, "investigate", side_effect=review),
        patch.object(coordinator, "dispatch") as worker,
    ):
        screen.return_value.drain.side_effect = drain
        screen.return_value.results = []
        candidates = coordinator.monitor(owner, tmp_path, {}, done, cancel)
    if aborted:
        assert not candidates
        worker.assert_called_once_with(
            ANY,
            "interrupt",
            {"id": "approved", "revision": "1"},
            database=owner.database,
        )
    else:
        assert len(candidates) == 1
        worker.assert_not_called()


def test_cancelled_intake_cannot_reserve_another_turn(tmp_path: Path) -> None:
    """A stopped capture cannot spend Credits on the next review."""
    cancel = Event()
    cancel.set()
    owner = Mock()
    owner.api.return_value = {
        "online": "estimated",
        "budget": {
            "allow_credits": True,
            "deadline_seconds": 60,
            "analyst": {"model": "gpt-6.1-terra", "reasoning": "medium"},
        },
    }
    with patch.object(subscription, "dispatch") as worker:
        with pytest.raises(Stopped, match="before dispatch"):
            subscription.turn(
                owner, tmp_path, {"kind": "investigation"}, cancel=cancel
            )
        worker.assert_not_called()
    assert not (tmp_path / "meter").exists()
