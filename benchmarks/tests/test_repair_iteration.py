"""Exercise the supervisor across one execution retry and one edit revision."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from memscope_runner.workflow.planning import Plan, revise_repair

from benchmarks.repair.execution import (
    ComparisonOutcome,
    IsolatedTimeout,
    Verification,
)


def test_retry_and_revision_share_the_same_frozen_workload(
    tmp_path: Path,
) -> None:
    """The timeout reuses the candidate, and the failed edit reuses the criteria."""
    owner = Mock()
    owner.api.return_value = {"repair_attempts": [{"revisable": True}]}
    branch = Verification(Mock(), owner, tmp_path)
    plan = Plan(
        finding={"id": "finding", "revision": "1"},
        source="The source preserves two independently supported facts.",
        proposal={
            "affected_task": "What is the approved shipping method?",
            "normal_task": "How many pallets are scheduled?",
            "replacement": "Use pickup. Four pallets are scheduled.",
        },
        review={
            "neutral": True,
            "independent_control": True,
            "supported": True,
            "basis": "Separate documented facts",
            "state_reference": "Pickup and three pallets",
            "affected_expectation": "Pickup",
            "normal_expectation": "Three pallets",
        },
    )
    revised = replace(
        plan,
        proposal={**plan.proposal, "replacement": "Pickup. Three pallets."},
    )
    attempts = []

    def compare(current: Verification, intake: Path, submitted: Plan) -> None:
        assert intake == tmp_path
        attempts.append((current.root, submitted))
        if len(attempts) == 1:
            folder = current.root / "pair"
            folder.mkdir()
            (folder / "admission.json").write_text('{"experiment_id":"one"}')
            raise IsolatedTimeout()
        if len(attempts) == 2:
            raise ComparisonOutcome("not_verified", "regression")

    with (
        patch.object(Verification, "compare", compare),
        patch(
            "benchmarks.repair.execution.dispatch", return_value={"retry": True}
        ) as repair,
        patch(
            "benchmarks.repair.execution.revise_repair", return_value=revised
        ) as revise,
    ):
        winner = branch.compare_with_recovery(tmp_path, plan)

    assert attempts == [
        (tmp_path, plan),
        (tmp_path / "execution-2", plan),
        (tmp_path / "execution-3", revised),
    ]
    assert winner.root == tmp_path / "execution-3"
    assert revised.review == plan.review
    assert repair.call_args.args[2]["method"] == "stop_execution"
    revise.assert_called_once_with(owner, winner.root, plan)


@pytest.mark.parametrize("include_anchor", [True, False])
def test_related_repair_keeps_the_frozen_review_and_checks_each_source(
    tmp_path: Path,
    include_anchor: bool,
) -> None:
    """An independently reviewed companion extends only the state obligations."""
    finding: dict[str, object] = {"id": "finding", "revision": "1"}
    subject = {"source_id": "store", "event_id": "notes-write"}
    normal_task = "Which desk receives the load?"
    affected_task = "What has been confirmed about Birch?"
    proposal: dict[str, object] = {
        "affected_task": affected_task,
        "normal_task": normal_task,
        "replacement": "The load is awaiting confirmation.",
    }
    prior: dict[str, object] = {
        "neutral": True,
        "independent_control": True,
        "supported": True,
        "revisable": False,
        "basis": "Both questions cite an independent source.",
        "retained": {"source_quote": "desk", "memory_quote": "desk"},
        "correction_evidence": [{"concern": 0, "source_quotes": ["awaiting"]}],
        "state_reference": "Approved anchor state",
        "affected_expectation": "Confirmation remains pending.",
        "normal_expectation": "Front desk.",
    }
    owner = Mock()
    owner.api.return_value = {
        **proposal,
        "replacement": proposal["replacement"] if include_anchor else None,
        "related_edits": [
            {
                "subject": subject,
                "finding": {"id": "notes", "revision": "2"},
                "replacement": "Front desk notes say confirmation was pending.",
            }
        ],
    }
    original = {
        "subject": subject,
        "finding": {"reason": "Notes were not confirmed"},
        "source": "Front desk reported that verification was pending.",
        "original": "Front desk confirmed Birch.",
    }
    proof = {
        "retained": {
            "source_quote": "Front desk",
            "memory_quote": "Front desk",
        },
        "correction_evidence": [
            {"concern": 0, "source_quotes": ["was pending"]}
        ],
    }
    state = {
        "subject": subject,
        "native_id": "notes",
        "criteria": "Scoped notes",
    }
    with (
        patch(
            "memscope_runner.workflow.planning.turn",
            side_effect=[
                {"proposal_recorded": True},
                {"records": [{"key": 0, **proof}]},
            ],
        ) as actor,
        patch(
            "memscope_runner.workflow.planning.dispatch",
            side_effect=[
                {"records": [original]},
                {
                    "decision": "accepted",
                    "state_reference": prior["state_reference"],
                    "related_state": [state],
                },
            ],
        ) as worker,
    ):
        plan = revise_repair(
            owner, tmp_path, Plan(finding, "Anchor's source", proposal, prior)
        )
    assert plan is not None
    assert (plan.proposal["replacement"] is not None) == include_anchor
    assert plan.review == {**prior, "related_state": [state]}
    assert actor.call_args.args[3] == {"records": [{"key": 0, **original}]}
    reviewed = worker.call_args.args[2]
    assert reviewed["normal_task"] == normal_task
    assert reviewed["affected_task"] == affected_task
    assert reviewed["review"]["related_evidence"] == [
        {"subject": subject, **proof}
    ]
