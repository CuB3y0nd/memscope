"""Exercise the supervisor across one execution retry and one edit revision."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from memscope_runner.workflow.planning import Plan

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
