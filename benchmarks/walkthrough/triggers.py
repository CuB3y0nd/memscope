"""Enroll the live checks and retain the settings shown in Workbench."""

from memscope_runner.fields import record, text
from memscope_runner.worker import WORKER, dispatch
from memscope_runner.workflow.screening import AUTOMATED_MEMORY_CHECKS

from benchmarks.repair.workload import approve_preset
from benchmarks.runner.deployment import Journal


def enroll(owner: Journal, *, investigate: bool) -> list[dict[str, object]]:
    """Start screening on the registered backend for every supported preset."""
    source = owner.attempt.capture["backend"]["id"]
    approvals = []
    with owner.owner():
        for preset, name in AUTOMATED_MEMORY_CHECKS.items():
            approval = approve_preset(
                WORKER,
                preset,
                source,
                name=name,
                continuous=True,
                investigate=investigate,
            )
            dispatch(WORKER, "enroll", approval)
            approvals.append(approval)
    return approvals


def capture(owner: Journal) -> dict[str, object]:
    """Record the public catalog and exact approved definitions from the live API."""
    approvals = []
    for item in owner.api_list("checks/approvals"):
        binding = record(item)
        ref = record(binding["check"])
        route = f"checks/approvals/{text(ref['id'])}/{text(ref['revision'])}"
        approvals.append({"binding": binding, "definition": owner.api(route)})
    return {
        "templates": owner.api_list("checks/templates"),
        "sources": owner.api_list("checks/sources"),
        "approvals": approvals,
    }
