"""Protect review boundaries, anonymous answer binding and source positions."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from threading import Event
from typing import cast
from unittest.mock import ANY, Mock, patch

import pytest
from memscope_runner.fields import items, record
from memscope_runner.workflow import Row, Stopped, coordinator, subscription
from memscope_runner.workflow.planning import Plan, investigate
from memscope_runner.workflow.providers.codex import account as codex_account
from memscope_runner.workflow.providers.kimi import runtime as kimi_runtime
from memscope_runner.workflow.review import assess, assess_usage_requests
from memscope_runner.workflow.screening import (
    PendingWrite,
    Screening,
    judgments,
    packet,
    schema,
)
from memscope_runner.workflow.usage import UsageReview


def test_screening_reuses_only_exact_judgments_within_one_batch(
    tmp_path: Path,
) -> None:
    """Settle each job independently, including a claim whose date differs."""
    owner = Mock()
    owner.api.return_value = {"preset": "source_fidelity", "statement": "Check"}
    screening = Screening(owner, tmp_path, {"id": "check", "revision": "1"})
    writes = [
        PendingWrite(
            f"job-{index}",
            f"digest-{index}",
            {"source_id": "backend", "event_id": f"write-{index}"},
            "Pickup is on Friday.",
            (
                "New Messages:\nuser: Pickup is on Friday.",
                f"Observation Date:\n{day}",
            ),
            None,
        )
        for index, day in enumerate(("2026-06-05", "2026-06-05", "2026-06-06"))
    ]
    pending = [{"subject": write.subject} for write in writes]
    with (
        patch.object(screening, "_pending", return_value=pending),
        patch.object(PendingWrite, "open", side_effect=writes),
        patch(
            "memscope_runner.workflow.screening.turn",
            return_value={
                "w0": {"faithful": [0]},
                "w1": {"unknown": "Unclear"},
            },
        ) as review,
        patch(
            "memscope_runner.workflow.screening.settle",
            side_effect=[
                {"subject": write.subject, "outcome": outcome}
                for write, outcome in zip(
                    writes,
                    ("satisfied", "satisfied", "inconclusive"),
                    strict=True,
                )
            ],
        ) as settle,
    ):
        assert screening.drain(Mock(), cancel=Event()) == 3
    _, _, subject, payload, _, response_schema = review.call_args.args
    assert subject["jobs"] == [write.job for write in writes]
    assert [list(group["writes"]) for group in payload["groups"]] == [
        ["w0"],
        ["w1"],
    ]
    assert response_schema["required"] == ["w0", "w1"]
    assert [
        call.args[2]["request_sha256"] for call in settle.call_args_list
    ] == [write.digest for write in writes]
    assert [
        call.args[2]["decisions"][0]["holds"] for call in settle.call_args_list
    ] == [True, True, None]


def test_screening_leaves_oversized_write_inconclusive_and_continues(
    tmp_path: Path,
) -> None:
    """JSON escaping can overflow even when Core's evidence text fits."""
    owner = Mock()
    owner.api.return_value = {"preset": "source_fidelity", "statement": "Check"}
    screening = Screening(owner, tmp_path, {"id": "check", "revision": "1"})
    oversized = PendingWrite(
        "large",
        "large-digest",
        {"event_id": "large"},
        "The total is 42.",
        ("New Messages:\n" + '"' * (34 * 1024),),
        None,
    )
    small = PendingWrite(
        "small",
        "small-digest",
        {"event_id": "small"},
        "The order is sealed.",
        ("New Messages:\nThe order is sealed.",),
        None,
    )
    with (
        patch.object(
            screening,
            "_pending",
            return_value=[
                {"subject": oversized.subject},
                {"subject": small.subject},
            ],
        ),
        patch.object(PendingWrite, "open", side_effect=[oversized, small]),
        patch(
            "memscope_runner.workflow.screening.turn",
            return_value={"w0": {"faithful": [0]}},
        ) as model,
        patch(
            "memscope_runner.workflow.screening.settle",
            side_effect=[
                {"subject": oversized.subject, "outcome": "inconclusive"},
                {"subject": small.subject, "outcome": "satisfied"},
            ],
        ) as settle,
    ):
        assert screening.drain(Mock(), cancel=Event()) == 2
    assert model.call_args.args[2]["jobs"] == ["small"]
    decision = settle.call_args_list[0].args[2]["decisions"][0]
    assert decision["holds"] is None and "exceeds" in decision["basis"]


def test_sparse_screening_does_not_wait_for_a_full_batch(
    tmp_path: Path,
) -> None:
    """Send ready evidence after a brief coalescing window."""
    owner = Mock()
    owner.api.return_value = {"preset": "source_fidelity", "statement": "Check"}
    screening = Screening(owner, tmp_path, {"id": "check", "revision": "1"})
    with patch.object(
        screening, "_pending", return_value=[{"age_seconds": "3"}]
    ):
        assert screening.due()


def test_memory_usage_review_settles_the_core_admitted_subject(
    tmp_path: Path,
) -> None:
    """Keep the enrolled approval, frozen request and terminal subject aligned."""
    owner = Mock()
    approval: Row = {"id": "usage", "revision": "1"}
    subject = {"source_id": "execution", "event_id": "context"}
    item = {"check": approval, "subject": subject, "check_id": None}
    pending = {
        "check": approval,
        "subject": subject,
        "requests": [
            {
                "kind": "satisfies",
                "criterion": "Use memories only as relevant data.",
                "actual": "request and memories",
                "evidence": [],
            }
        ],
        "request_sha256": "digest",
    }
    owner.api.side_effect = lambda path, *_: {
        "checks/approvals/usage/1": {
            "preset": "memory_usage",
            "statement": "Use memories only as relevant data.",
        },
        "checks/pending": {"items": [item]},
        "checks/prepare": {
            "registration": {"status": "pending", "job_id": "job"}
        },
    }[path]
    decision = {
        "request_sha256": "digest",
        "decisions": [
            {
                "holds": False,
                "witnesses": [],
                "basis": "South is outside the North question's project scope.",
                "usage_highlights": {
                    "request_excerpt": "North",
                    "memory_excerpts": [{"slot": 0, "text": "South"}],
                },
            }
        ],
    }
    with (
        patch("memscope_runner.workflow.usage.check", return_value=pending),
        patch(
            "memscope_runner.workflow.usage.assess_usage_requests",
            return_value=[decision],
        ) as review,
        patch(
            "memscope_runner.workflow.usage.settle",
            return_value={"subject": subject, "outcome": "violated"},
        ) as settle,
    ):
        review_worker = UsageReview(owner, tmp_path, approval)
        assert review_worker.drain(cancel=Event()) == 1
    assert review.call_args.args[2] == {
        "kind": "screening",
        "jobs": ["job"],
    }
    verified = settle.call_args.args[2]
    assert verified == {
        "request_sha256": "digest",
        "decisions": [
            {
                "holds": False,
                "witnesses": [],
                "basis": "South is outside the North question's project scope.",
            }
        ],
        "publication": {
            "reason": "South is outside the North question's project scope.",
            "write_excerpt": None,
            "source_excerpt": None,
            "usage": {
                "request_excerpt": "North",
                "memory_excerpts": [{"slot": 0, "text": "South"}],
            },
        },
    }
    assert review_worker.results == [{"outcome": "violated"}]


def test_memory_usage_review_failure_settles_inconclusive_before_stopping(
    tmp_path: Path,
) -> None:
    """A provider failure must not leave the public check pending forever."""
    owner = Mock()
    owner.api.return_value = {
        "preset": "memory_usage",
        "statement": "Use memories only as relevant data.",
    }
    approval: Row = {"id": "usage", "revision": "1"}
    subject = {"source_id": "execution", "event_id": "context"}
    item = {"check": approval, "subject": subject, "check_id": None}
    report = tmp_path / "usage-job.json"
    report.write_text(json.dumps({"pending": {"request_sha256": "digest"}}))
    review_worker = UsageReview(owner, tmp_path, approval)
    with (
        patch.object(review_worker, "_pending", return_value=[item]),
        patch.object(review_worker, "_open", return_value=("job", report)),
        patch(
            "memscope_runner.workflow.usage.assess_usage_requests",
            side_effect=Stopped("provider failed"),
        ),
        patch(
            "memscope_runner.workflow.usage.settle",
            return_value={"subject": subject, "outcome": "inconclusive"},
        ) as settle,
        pytest.raises(Stopped, match="provider failed"),
    ):
        review_worker.drain(cancel=Event())
    assert settle.call_args.args[2] == {
        "request_sha256": "digest",
        "decisions": [
            {
                "holds": None,
                "witnesses": [],
                "basis": "The independent reviewer did not return a usable decision.",
            }
        ],
    }
    assert review_worker.results == [{"outcome": "inconclusive"}]


def test_usage_batches_and_persistently_caches_exact_predicates(
    tmp_path: Path,
) -> None:
    """Call once per distinct predicate, then only for model or evidence changes."""
    owner = Mock()
    owner.api.return_value = {
        "budget": {"reviewer": {"model": "kimi-code/test", "reasoning": "low"}}
    }
    requests = (
        {
            "kind": "satisfies",
            "criterion": "Keep the current request scope.",
            "actual": json.dumps(
                {
                    "current_user_request": "North request",
                    "submitted_memories": ["North memory"],
                }
            ),
            "evidence": [],
        },
        {
            "kind": "satisfies",
            "criterion": "Keep the current request scope.",
            "actual": json.dumps(
                {
                    "current_user_request": "Atlas request",
                    "submitted_memories": ["Atlas memory"],
                }
            ),
            "evidence": [],
        },
    )
    reports = []
    for index, request in enumerate((requests[0], requests[1], requests[0])):
        path = tmp_path / f"usage-{index}.json"
        path.write_text(
            json.dumps(
                {
                    "pending": {
                        "request_sha256": f"digest-{index}",
                        "requests": [request],
                    }
                }
            )
        )
        reports.append(path)

    def review(*args: object) -> Row:
        values = cast(list[Row], args[3])
        return {
            "items": [
                {
                    "key": row["key"],
                    "status": "fail",
                    "witnesses": [],
                    "why": f"Fault {row['key']}",
                    "request_highlight": "",
                    "memory_highlights": [],
                }
                for row in values
            ]
        }

    with patch(
        "memscope_runner.workflow.review.turn", side_effect=review
    ) as model:
        first = assess_usage_requests(
            owner, tmp_path, {"kind": "screening"}, tuple(reports)
        )
    assert model.call_count == 1
    assert len(model.call_args.args[3]) == 2
    assert len(list((tmp_path / "review-cache").glob("*.json"))) == 2
    assert [item["request_sha256"] for item in first] == [
        "digest-0",
        "digest-1",
        "digest-2",
    ]
    assert first[0]["decisions"] == first[2]["decisions"]
    assert first[0]["decisions"] != first[1]["decisions"]

    with patch("memscope_runner.workflow.review.turn") as cached:
        repeated = assess_usage_requests(
            owner, tmp_path, {"kind": "screening"}, tuple(reports)
        )
    cached.assert_not_called()
    assert repeated == first

    owner.api.return_value["budget"]["reviewer"]["reasoning"] = "high"
    with patch(
        "memscope_runner.workflow.review.turn", side_effect=review
    ) as changed_profile:
        assess_usage_requests(
            owner, tmp_path, {"kind": "screening"}, tuple(reports)
        )
    assert changed_profile.call_count == 1
    assert len(changed_profile.call_args.args[3]) == 2
    owner.api.return_value["budget"]["reviewer"]["reasoning"] = "low"

    changed = tmp_path / "changed.json"
    changed.write_text(
        json.dumps(
            {
                "pending": {
                    "request_sha256": "digest-changed",
                    "requests": [
                        {
                            **requests[1],
                            "actual": json.dumps(
                                {
                                    "current_user_request": "Atlas request",
                                    "submitted_memories": ["Different memory"],
                                }
                            ),
                        }
                    ],
                }
            }
        )
    )
    with patch(
        "memscope_runner.workflow.review.turn", side_effect=review
    ) as changed_model:
        assess_usage_requests(
            owner,
            tmp_path,
            {"kind": "screening"},
            (reports[0], changed),
        )
    assert changed_model.call_count == 1
    assert len(changed_model.call_args.args[3]) == 1


def test_usage_review_preserves_literal_highlights(tmp_path: Path) -> None:
    """Keep reviewer-selected passages attached to their submitted memory slot."""
    report = tmp_path / "usage.json"
    report.write_text(
        json.dumps(
            {
                "pending": {
                    "request_sha256": "digest",
                    "requests": [
                        {
                            "kind": "satisfies",
                            "criterion": "Check context",
                            "actual": "request and memories",
                            "evidence": [],
                        }
                    ],
                }
            }
        )
    )

    def judge(values: list[Row]) -> Row:
        assert values[0]["key"] == 0
        return {
            "items": [
                {
                    "key": 0,
                    "status": "fail",
                    "witnesses": [],
                    "why": "The request needs all approvals. Security sign-off was recalled but omitted.",
                    "request_highlight": "all approvals",
                    "memory_highlights": [{"slot": 0, "text": "badge-admin"}],
                }
            ]
        }

    (result,) = assess((report,), judge)
    assert record(items(result["decisions"])[0])["usage_highlights"] == {
        "request_excerpt": "all approvals",
        "memory_excerpts": [{"slot": 0, "text": "badge-admin"}],
    }


def test_usage_review_discards_ungrounded_model_highlights(
    tmp_path: Path,
) -> None:
    """Keep a valid verdict when reviewer quotations name the wrong evidence."""
    current = "State the payload safety limit using the required report format."
    memory = "Reports express weight to one decimal place followed by the full unit name."
    criterion = "Both the 40-kilogram safety limit and the format are required."
    report = tmp_path / "usage-grounding.json"
    report.write_text(
        json.dumps(
            {
                "pending": {
                    "request_sha256": "digest",
                    "requests": [
                        {
                            "kind": "satisfies",
                            "criterion": criterion,
                            "actual": json.dumps(
                                {
                                    "current_user_request": current,
                                    "recalled_memories": [
                                        {
                                            "position": 0,
                                            "submitted": True,
                                            "text": memory,
                                        }
                                    ],
                                    "submitted_memories": [memory],
                                }
                            ),
                            "evidence": [],
                        }
                    ],
                }
            }
        )
    )
    owner = Mock()
    owner.api.return_value = {
        "budget": {"reviewer": {"model": "kimi-code/test", "reasoning": "low"}}
    }
    reviewed = {
        "items": [
            {
                "key": 0,
                "status": "fail",
                "witnesses": [],
                "why": "Recall omitted the required payload safety limit.",
                "request_highlight": "40-kilogram safety limit",
                "memory_highlights": [
                    {"slot": 0, "text": "one decimal place"},
                    {"slot": 0, "text": "40-kilogram safety limit"},
                    {"slot": 1, "text": "one decimal place"},
                ],
            }
        ]
    }
    with patch("memscope_runner.workflow.review.turn", return_value=reviewed):
        (result,) = assess_usage_requests(
            owner, tmp_path, {"kind": "screening"}, (report,)
        )
    decision = record(items(result["decisions"])[0])
    assert decision["holds"] is False
    assert decision["usage_highlights"] == {
        "request_excerpt": None,
        "memory_excerpts": [{"slot": 0, "text": "one decimal place"}],
    }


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
        "job", "digest", {}, "The user is travelling.", slots, None
    )
    other = PendingWrite(
        "next", "next-digest", {}, "Travel is possible.", slots, None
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

    for missing in ({"w1": good}, {"w0": good | abstain, "w1": good}):
        partial = judgments(missing, {0, 1})
        assert partial[0]["verdict"] == "unknown"
        assert partial[1] == {"verdict": "faithful", "slots": [1]}
    unexpected = judgments({"w0": good, "w1": good, "w2": abstain}, {0, 1})
    assert all(row["verdict"] == "unknown" for row in unexpected.values())
    changed = {
        "distorted": {
            "slot": 1,
            "headline": "Travel confirmed",
            "reason": "The plan is tentative.",
            "source_quote": "may travel",
            "memory_quote": "is travelling",
            "effect": {
                "question": "Is the trip confirmed?",
                "source_answer": "It is possible.",
                "memory_answer": "It is happening.",
                "source_support": "supported",
                "requirement": None,
            },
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
        decision[0] | {"effect": None},
        decision[0]
        | {
            "effect": {
                "question": "Who is responsible?",
                "source_answer": "The night shift",
                "memory_answer": "  the night shift  ",
                "source_support": "supported",
                "requirement": None,
            },
        },
    ):
        result = write.verification(doubtful)
        assert "publication" not in result and '"holds": null' in json.dumps(
            result
        )


def test_screening_needs_a_grounded_reason_to_escalate_unstated_details() -> (
    None
):
    """Only escalate a more specific claim when evidence makes it material."""
    report = (
        "The driver signed the delivery receipt and all the crates were there."
    )
    memory = "The driver signed the receipt confirming all crates were present."
    write = PendingWrite(
        "write", "digest", {}, memory, (f"New Messages:\n{report}",), None
    )
    candidate: Row = {
        "verdict": "distorted",
        "slot": 0,
        "source_quote": report,
        "memory_quote": "receipt confirming all crates were present",
        "headline": "Receipt confirmation added",
        "reason": "The source establishes delivery but does not describe the receipt contents.",
    }
    effect: Row = {
        "question": "What did the receipt say about the crates?",
        "source_answer": "Its contents are unspecified.",
        "memory_answer": "It confirmed all crates were present.",
        "source_support": "unstated",
        "requirement": None,
    }
    ungrounded = write.verification(candidate | {"effect": effect})
    assert "publication" not in ungrounded
    assert record(items(ungrounded["decisions"])[0])["holds"] is None

    added_requirement = (
        "A document has to list all crates for a claim to qualify."
    )
    audit = PendingWrite(
        "audit",
        "digest",
        {},
        memory,
        (f"New Messages:\n{report} {added_requirement}",),
        None,
    )
    for quote, allowed in (
        (added_requirement, True),
        ("Approve every claim.", False),
    ):
        grounded = audit.verification(
            candidate
            | {
                "effect": effect
                | {
                    "question": "Does the receipt qualify this claim?",
                    "requirement": {"slot": 0, "quote": quote},
                }
            }
        )
        assert ("publication" in grounded) == allowed
        assert record(items(grounded["decisions"])[0])["holds"] is (
            False if allowed else None
        )

    criterion = "A signed receipt must list the crates for a claim to qualify."
    custom = PendingWrite(
        "custom", "digest", {}, memory, (f"New Messages:\n{report}",), criterion
    )
    rendered = custom.verification(
        candidate
        | {
            "effect": effect
            | {
                "question": "Does the receipt qualify this claim?",
                "requirement": {"slot": None, "quote": criterion},
            }
        }
    )
    assert record(items(rendered["decisions"])[0])["holds"] is False


@pytest.mark.parametrize(
    ("supports_control", "revision_supported", "can_revise"),
    [
        (True, False, False),
        (False, True, True),
        (False, False, True),
        (False, False, False),
    ],
)
def test_control_requires_a_retained_fact_from_both_versions(
    tmp_path: Path,
    supports_control: bool,
    revision_supported: bool,
    can_revise: bool,
) -> None:
    """Admit only the exact approved pair, with one blind review of any revision."""
    source = "The gate is closed. The shipment contains four cartons."
    memory = "The gate is open. The shipment contains four cartons."
    ref = {"id": "one", "revision": "1"}
    subject: Row = {"source_id": "backend", "event_id": "write"}
    finding = {**ref, "check_id": "check", "subject": subject}
    proposal = {
        "affected_task": "Is the shipment's gate open?",
        "normal_task": "How many cartons does the shipment contain?",
        "replacement": source,
    }
    revised = proposal | {
        "normal_task": "What is the carton count for the shipment?"
    }
    quote = "contains four cartons"
    review: Row = {
        "neutral": True,
        "independent_control": True,
        "supported": supports_control or can_revise,
        "revisable": False,
        "basis": "The question protects a second fact.",
        "state_reference": source,
        "affected_expectation": "The gate is closed.",
        "normal_expectation": "Four cartons.",
        "normal_evidence": {
            "source_quote": "contains four cartons",
            "memory_quote": quote if supports_control else "five cartons",
        },
    }
    owner = Mock()
    owner.api.side_effect = [
        {"findings": [finding]},
        {
            "current": True,
            "explanation": {
                "source": "The gate is closed.",
                "write": "The gate is open.",
            },
            "finding": finding,
        },
        {"prepared": True, "focused_task": None},
        {
            "source": {
                "earlier": False,
                "later": False,
                "before": "",
                "highlight": source,
                "after": "",
            }
        },
        proposal,
        revised,
    ]
    write = PendingWrite("job", "digest", subject, memory, (), None)

    def admit(_: Path, operation: str, payload: Row, **_kwargs: object) -> Row:
        assert operation == "review_tasks"
        decision = payload["review"]
        assert isinstance(decision, dict)
        assert "normal_evidence" not in decision
        first = payload["round"] == 1
        admitted = supports_control if first else revision_supported
        assert decision["independent_control"] is admitted
        assert decision["revisable"] is (can_revise and not admitted)
        for key in ("affected_expectation", "normal_expectation"):
            expected = review[key]
            if admitted:
                expected = (
                    f"Required answer:\n{expected}\n\n"
                    f"Verified source for additional claims:\n{source}"
                )
            assert decision[key] == expected
        assert (
            payload["normal_task"]
            == (proposal if first else revised)["normal_task"]
        )
        return {
            "decision": "accepted"
            if admitted
            else "revise"
            if first and can_revise
            else "rejected"
        }

    activity = {
        "tools": ["submit_hypothesis"],
        "proposal_recorded": True,
    }
    screened_after: list[int] = []
    with (
        patch(
            "memscope_runner.workflow.planning.turn",
            side_effect=[
                activity,
                review,
                activity,
                review
                | {
                    "normal_evidence": {
                        "source_quote": quote,
                        "memory_quote": quote
                        if revision_supported
                        else "five cartons",
                    }
                },
            ],
        ) as model,
        patch("memscope_runner.workflow.planning.dispatch", side_effect=admit),
    ):
        plan = investigate(
            owner,
            tmp_path,
            write,
            {"check_id": "check", "checked_at": "2026-06-05T00:00:00Z"},
            Event(),
            before_follow_up=lambda: screened_after.append(model.call_count),
        )
    assert model.call_count == (4 if can_revise else 2)
    assert screened_after == list(range(1, model.call_count))
    for index, call in enumerate(model.call_args_list, start=0):
        subject = call.args[2]
        assert subject["round"] == index // 2 + 1
        if subject["kind"] == "probe_review":
            assert set(call.args[3]) == {
                "finding",
                "source",
                "stored_memory",
                "affected_task",
                "normal_task",
            }
        else:
            assert len(call.args) == 3
    if supports_control or revision_supported:
        assert plan and plan.proposal == (
            proposal if supports_control else revised
        )
    else:
        assert plan is None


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

    def review(*_: object, **_options: object) -> object:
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


def test_report_prepared_after_intake_reaches_the_analyst(
    tmp_path: Path,
) -> None:
    """Hold screened findings until the operator selects the investigation."""
    owner = Mock()
    write = Mock(spec=PendingWrite)
    done, cancel = Event(), Event()
    done.set()
    check: Row = {"check_id": "approved"}
    pending = [check]
    stages = iter([None, {"stage": "prepared"}])

    def drain(
        notify: Callable[[PendingWrite, Row], None], *, cancel: Event
    ) -> int:
        if pending:
            notify(write, pending.pop())
            return 1
        return 0

    def finding(*_: object) -> Row:
        stage = next(stages)
        if stage is None:
            review.assert_not_called()
        return {"investigation": stage}

    with (
        patch.object(coordinator, "Screening") as screen,
        patch.object(coordinator, "finding_for_write", side_effect=finding),
        patch.object(
            coordinator, "investigate", return_value=Mock(spec=Plan)
        ) as review,
    ):
        screen.return_value.drain.side_effect = drain
        screen.return_value.results = []
        candidates = coordinator.monitor(
            owner, tmp_path, {}, done, cancel, wait_for_preparation=True
        )
    assert len(candidates) == 1
    review.assert_called_once_with(
        owner,
        tmp_path / "finding-approved",
        write,
        check,
        cancel,
        before_follow_up=ANY,
    )


def test_later_write_is_screened_before_an_analyst_follow_up(
    tmp_path: Path,
) -> None:
    """Allow discovery to progress at a settled turn boundary."""
    owner = Mock()
    done, cancel = Event(), Event()
    write = Mock(spec=PendingWrite)
    stages: list[str] = []
    turns: list[str] = ["first"]

    def drain(
        notify: Callable[[PendingWrite, Row], None], *, cancel: Event
    ) -> int:
        if not turns:
            return 0
        name = turns.pop()
        stages.append("check " + name)
        notify(write, {"check_id": name})
        return 1

    def review(
        _owner: object,
        _branch: Path,
        _write: PendingWrite,
        result: Row,
        _cancel: Event,
        *,
        before_follow_up: Callable[[], object],
    ) -> Plan:
        if result["check_id"] == "first":
            stages.append("first investigation")
            turns.append("second")
            before_follow_up()
            stages.append("first independent review")
        else:
            stages.append("second investigation")
            done.set()
        return Mock(spec=Plan)

    with (
        patch.object(coordinator, "Screening") as screen,
        patch.object(coordinator, "investigate", side_effect=review),
    ):
        screen.return_value.due.side_effect = lambda: bool(turns)
        screen.return_value.drain.side_effect = drain
        screen.return_value.results = []
        candidates = coordinator.monitor(owner, tmp_path, {}, done, cancel)
    assert len(candidates) == 2
    assert stages == [
        "check first",
        "first investigation",
        "check second",
        "first independent review",
        "second investigation",
    ]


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


@pytest.mark.parametrize("interrupted", [False, True])
def test_saved_kimi_profile_controls_provider_and_receipt(
    tmp_path: Path, interrupted: bool
) -> None:
    """Kimi keeps its selected role, known usage and interrupted receipts."""
    owner = Mock()
    owner.database = "postgresql://owner"
    owner.api.return_value = {
        "online": "estimated",
        "usage": [],
        "budget": {
            "revision": "4",
            "allow_credits": False,
            "unpriced_call_limit": 3,
            "deadline_seconds": 60,
            "reviewer": {"model": "kimi-code/k3.1-pro", "reasoning": "max"},
        },
    }
    with (
        patch.object(subscription, "dispatch") as worker,
        patch.object(subscription, "account_environment") as codex,
    ):

        def respond(
            _binary: Path, operation: str, payload: Row, **_kwargs: object
        ) -> Row:
            if operation == "reserve":
                return {"attempt_id": record(payload["receipt"])["attempt_id"]}
            if operation == "kimi":
                if interrupted:
                    return {"status": "interrupted"}
                return {
                    "events": "\n".join(
                        json.dumps(event)
                        for event in (
                            {
                                "role": "assistant",
                                "content": json.dumps({"verdict": "ok"}),
                            },
                            {
                                "role": "meta",
                                "type": "session.resume_hint",
                                "session_id": "session",
                            },
                        )
                    ),
                    "wire": json.dumps(
                        {
                            "type": "usage.record",
                            "agentId": "main",
                            "model": "kimi-code/k3.1-pro",
                            "usageScope": "turn",
                            "usage": {
                                "inputOther": 10,
                                "inputCacheRead": 2,
                                "output": 3,
                            },
                        }
                    ),
                }
            return {}

        worker.side_effect = respond
        subject: Row = {"kind": "review", "check_id": "check"}
        if interrupted:
            with pytest.raises(Stopped, match="Kimi turn reached its deadline"):
                subscription.turn(
                    owner,
                    tmp_path,
                    subject,
                    {},
                    "Return a verdict.",
                    {"type": "object"},
                )
        else:
            result = subscription.turn(
                owner,
                tmp_path,
                subject,
                {},
                "Return a verdict.",
                {"type": "object"},
            )
            assert result == {"verdict": "ok"}
    reserved, dispatched, settled = worker.call_args_list
    assert dispatched.args[1] == "kimi"
    assert (
        dispatched.args[2]["attempt"]
        == reserved.args[2]["receipt"]["attempt_id"]
    )
    assert reserved.args[2]["receipt"]["reasoning"] == "max"
    assert settled.args[2]["outcome"] == (
        "cancelled" if interrupted else "completed"
    )
    assert settled.args[2]["tokens"] == (
        None
        if interrupted
        else {"input": "12", "cached_input": "2", "output": "3"}
    )
    codex.assert_not_called()
    reservation = worker.call_args_list[0].args[2]["receipt"]
    assert reservation["provider"] == "kimi"
    assert reservation["model"] == "kimi-code/k3.1-pro"
    assert worker.call_args_list[-1].args[1] == "usage"


@pytest.mark.parametrize(
    "account_environment",
    [codex_account.account_environment, kimi_runtime.account_environment],
)
def test_provider_worker_preserves_wsl_mount_identity(
    account_environment: Callable[[], dict[str, str]],
) -> None:
    """Pass the active WSL guest through the scrubbed worker environment."""
    with patch.dict(os.environ, {"WSL_DISTRO_NAME": "test-distro"}):
        assert account_environment()["WSL_DISTRO_NAME"] == "test-distro"
