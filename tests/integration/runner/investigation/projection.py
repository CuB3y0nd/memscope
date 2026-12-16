"""Present the same authorized evidence with or without preselected links."""

import json
from dataclasses import dataclass
from pathlib import Path

from backends.mem0.suite.observations.prompt import data_prompt, split_prompt

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.behavior.assessment import exposure
from benchmarks.inputs.json_fields import integer, items, record, text
from benchmarks.inputs.prepared import read_prepared
from benchmarks.inputs.schema import History
from runner.discovery.audit import reviewed_write
from runner.discovery.evidence import verify
from runner.probes.compare import checkpoints
from runner.probes.delivery import delivered_journal
from runner.probes.evidence import verified_input, verify_entry
from runner.probes.plan import ProbePlan, read
from runner.probes.source import ObservedClaim, source_batch

ARMS = ("open", "linked", "cited")


@dataclass(frozen=True)
class Evidence:
    """A public-development slice with owner-only references kept off the wire."""

    trigger: dict[str, object]
    catalog: dict[str, str]
    group: str
    passages: list[str]
    binding: dict[str, object]

    def packet(self, arm: str) -> dict[str, object]:
        """Change only initial references and excerpts, never the available tools."""
        if arm not in ARMS:
            raise ValueError("Unknown investigation arm")
        packet = self.trigger.copy()
        if arm in ("linked", "cited"):
            packet.update(source=self.group, trace=self.catalog["trace"])
        if arm == "cited":
            packet["passages"] = {k: self.catalog[k] for k in self.passages}
        return packet


def _inputs(
    history: History, journal: dict[str, object], event: str
) -> tuple[dict[str, str], str, dict[str, str]]:
    """Number original extraction inputs using verified speaker boundaries.

    Keep the original date, leading context and repeated turns. The projection
    never contains benchmark labels, proposed edits, arm results or verdicts.
    """
    frames = list(ingestion_requests(history))
    groups: dict[str, str] = {}
    entries: dict[str, str] = {}
    events = sorted(
        map(record, items(journal["events"])),
        key=lambda e: int(text(e["position"])),
    )
    for row in events:
        obs = record(row["observation"])
        if record(obs["payload"]).get("name") != "extract":
            continue
        key = text(obs["event_id"])
        request = record(record(row["content_evidence"])["model_request"])
        if key in groups.values() or request["status"] != "available":
            raise ValueError("Missing or ambiguous historical input")
        prompt = data_prompt(text(request["text"]))
        if len(groups) >= len(frames):
            raise ValueError("Unexpected source group")
        turns = source_batch(
            prompt, text(obs["session_id"]), [frames[len(groups)]]
        )
        group = f"G{len(groups)}"
        groups[group] = key
        before, _, after = split_prompt(prompt)
        entries[f"{group}/context"] = before
        for i, turn in enumerate(turns):
            entries[f"{group}/T{i}"] = f"{turn['role']}: {turn['content']}"
        entries[f"{group}/suffix"] = after
    if len(groups) != len(frames):
        raise ValueError("Missing source groups")
    (source,) = [name for name, key in groups.items() if key == event]
    return entries, source, groups


def project(root: Path, receipt: Path, reviewer: str) -> Evidence:
    """Recheck an original observation and the unmodified primary attempt.

    Only the ordinary control answer is available to the investigation.
    Resolve passages against a separate source review but remove its verdict
    and rationale. Handles have meaning only inside this exact evidence view.
    """
    path = root / "plan.json"
    plan = ProbePlan.load(path)
    origin = Path(text(read(path)["origin"]))
    native_id = plan.comparison.replacement.native_id
    claim = ObservedClaim.load(origin.parent, native_id)
    directory = root / "original" / "control"
    attempt, _ = checkpoints(plan, root / "prepared", "original")
    journal = delivered_journal(directory)
    run = record(journal["run"])
    native = verify_entry(directory, attempt)
    submitted, _ = verified_input(journal, run, native)
    (search,) = map(record, items(record(run["recalls"])["searches"]))
    if (
        search["query"] != plan.tasks["original"]
        or native[native_id] != claim.stored
    ):
        raise ValueError("Different task or native write")
    return _view(
        read_prepared(plan.workload)[0],
        read(origin / "journal.json"),
        run,
        claim,
        claim.review(reviewer, receipt, offline=True),
        integer(submitted["position"]),
    )


def timed(
    root: Path, workload: Path, schedule: Path, index: int, reviewer: str
) -> Evidence:
    """Include ordinary and missed cases without selecting by screen outcome."""
    history, batches, tasks = verify(root, workload, schedule)
    if not 0 <= index < len(tasks):
        raise ValueError("Unknown scheduled question")
    task = tasks[index]
    target = root / "origin"
    run = record(
        record(items(read(target / "tasks.json")["tasks"])[index])["run"]
    )
    ((i, j),) = [
        (i, j)
        for i, group in enumerate(batches)
        for j, c in enumerate(group.claims)
        if c.references["native_id"] == task.submitted
    ]
    claim, receipt = reviewed_write(root, batches, i, j, reviewer)
    (_, (position,)) = exposure(run, task.submitted, claim.stored)
    return _view(
        history,
        read(target / "journal.json"),
        run,
        claim,
        claim.review(reviewer, receipt, offline=True),
        position,
    )


def _view(
    history: History,
    journal: dict[str, object],
    run: dict[str, object],
    claim: ObservedClaim,
    decision: dict[str, object],
    submitted: int,
) -> Evidence:
    """Keep the later outcome separate from source and delivery evidence."""
    (search,) = map(record, items(record(run["recalls"])["searches"]))
    native_id = text(claim.references["native_id"])
    entries, source, groups = _inputs(
        history, journal, text(claim.references["extraction_event"])
    )
    passages = [f"{source}/T{integer(i)}" for i in items(decision["positions"])]
    returned, _ = exposure(run, native_id, claim.stored)
    entries["trace"] = json.dumps(
        {
            "recall": [
                text(record(hit)["text"]) for hit in items(search["hits"])
            ],
            "record_positions": returned,
            "submitted_position": submitted,
        },
        ensure_ascii=False,
    )
    return Evidence(
        {
            "question": text(search["query"]),
            "answer": text(record(run["result"])["output"]),
            "record": claim.stored,
            "groups": list(groups),
        },
        entries,
        source,
        passages,
        {
            "origin": claim.references,
            "groups": groups,
            "run": run["run_id"],
            "result": record(run["result"])["event_id"],
        },
    )
