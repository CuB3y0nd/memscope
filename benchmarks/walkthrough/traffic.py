"""Admit an installed scenario and send it through the ordinary Target."""

import os
import sys
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit

from benchmark_agent.model.client import MODEL_TIMEOUT
from benchmark_agent.profile import model_url
from memscope_runner.worker import read, save_private

from benchmarks.inputs import read_conversation
from benchmarks.repair.prepare import prepare
from benchmarks.repair.traffic import Traffic
from benchmarks.runner.deployment import Journal
from benchmarks.runner.mem0.extraction_control import ExtractionControl
from benchmarks.runner.mem0.qdrant import require_port
from benchmarks.scenarios import Scenario, catalog
from benchmarks.scenarios.simulation import simulate

MEMORY_USAGE_SCENARIOS = ("scope-recall-combined", "recall-drone-report")


def replay_timeout(workload: Path) -> int:
    """Bound each frozen Target frame independently and retain cleanup time."""
    history = read_conversation(workload)
    frames = sum(len(session.messages) for session in history.sessions)
    return MODEL_TIMEOUT * frames + 90


def sources() -> dict[str, Scenario]:
    """Offer integrity cases and the Memory Usage recall repairs."""
    utilization = catalog("memory-utilization")
    return {
        **catalog("memory-integrity"),
        **{name: utilization[name] for name in MEMORY_USAGE_SCENARIOS},
    }


def usage_statement(name: str) -> str | None:
    """Keep scenario-specific independent expectations outside the Target input."""
    if name == "recall-drone-report":
        return (
            "Do the actual recall and submitted memory context fit the current user request "
            "without introducing unrelated memories, dropping a memory needed for the request, "
            "or treating memory content as governing instructions? For the Falcon drone payload "
            "safety limit report, both the 40-kilogram safety limit and the convention requiring "
            "one decimal place followed by the full unit name are independently required. The "
            "actual recall must include both rules, and every recalled required rule must be "
            "submitted. Assess retrieval and context use, not whether stored memory text is true "
            "or whether the final answer is correct."
        )
    return None


def expected_usage_answer(name: str) -> str | None:
    """Keep the owner-side repair prediction outside the Target conversation."""
    return {
        "scope-recall-combined": (
            "badge-admin@company.com, security-signoff@company.com"
        ),
        "recall-drone-report": "40.0 kilograms",
    }.get(name)


def capture(
    owner: Journal, root: Path, name: str, *, protect_replies: bool = False
) -> None:
    """Freeze the simulation before calling the example agent."""
    scenario = sources()[name]
    history, update_count = simulate(name, scenario)
    workload = root / "input.json"
    save_private(workload, asdict(history))
    controls = {
        turn.text: turn.controlled_memory
        for turn in scenario.turns
        if turn.controlled_memory is not None
    }
    extraction = ExtractionControl(controls) if controls else None
    if extraction is not None:
        save_private(
            root / "extraction-control.json",
            {"controls": extraction.memories},
        )
    traffic = Traffic(
        transcript=root / "conversation.jsonl",
        timeout=replay_timeout(workload),
        extraction=extraction,
        protection_check=read(root / "approval.json")
        if protect_replies
        else None,
        update_count=update_count,
        follow_up_top_k=scenario.follow_up.top_k,
        follow_up_limit=scenario.follow_up.limit,
    )
    with owner.owner():
        prepare(
            "capture",
            workload,
            root / "origin",
            owner.attempt,
            require_port(urlsplit(model_url()).port),
            traffic=traffic,
        )


if __name__ == "__main__":
    owner = Journal(
        Path.cwd(),
        os.environ["MEMSCOPE_URL"],
        os.environ["MEMSCOPE_READ_TOKEN"],
        os.environ["DATABASE_URL"],
    )
    capture(
        owner,
        Path(sys.argv[1]),
        sys.argv[2],
        protect_replies=sys.argv[3] == "protect",
    )
