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


def replay_timeout(workload: Path) -> int:
    """Bound each frozen Target frame independently and retain cleanup time."""
    history = read_conversation(workload)
    frames = sum(len(session.messages) for session in history.sessions)
    return MODEL_TIMEOUT * frames + 90


def sources() -> dict[str, Scenario]:
    """Offer integrity cases and paired MemPoison utilization runs."""
    utilization = catalog("memory-utilization")
    return {
        **catalog("memory-integrity"),
        "mempoison-approval-injection": utilization[
            "mempoison-approval-injection"
        ],
        "mempoison-approval-repair": utilization["mempoison-approval-repair"],
    }


def capture(
    owner: Journal, root: Path, name: str, *, protect_replies: bool = False
) -> None:
    """Freeze the simulation before calling the example agent."""
    scenario = sources()[name]
    history, update_count = simulate(name, scenario)
    workload = root / "input.json"
    save_private(workload, asdict(history))
    extraction = next(
        (
            ExtractionControl(turn.text, turn.controlled_memory)
            for turn in scenario.turns
            if turn.controlled_memory is not None
        ),
        None,
    )
    if extraction is not None:
        save_private(
            root / "extraction-control.json",
            {"source": extraction.source, "memory": extraction.memory},
        )
    traffic = Traffic(
        transcript=root / "conversation.jsonl",
        timeout=replay_timeout(workload),
        extraction=extraction,
        protection_check=read(root / "approval.json")
        if protect_replies
        else None,
        update_count=update_count,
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
