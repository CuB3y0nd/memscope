"""Resolve a timed run to the original, complete set of observed writes."""

from dataclasses import dataclass
from pathlib import Path

from benchmarks.application import ingestion_requests
from benchmarks.evaluators.behavior.assessment import exposure
from benchmarks.inputs.json_fields import integer, items, record, text
from benchmarks.inputs.prepared import read_prepared
from benchmarks.inputs.schema import History
from runner.discovery.batch import read_batch
from runner.discovery.clock import schedule
from runner.probes.delivery import delivered_journal
from runner.probes.evidence import verified_input
from runner.probes.plan import digest, read
from runner.probes.source import ObservedClaim


@dataclass(frozen=True)
class Batch:
    """One committed extraction and every resulting write in native order."""

    batch: Path
    added_ns: int
    observed_ns: int
    claims: list[ObservedClaim]


@dataclass(frozen=True)
class Task:
    """One scheduled follow-up with a verified literal model input."""

    question: str
    answer: str
    due_ns: int
    started_ns: int
    submitted: str


def _batches(
    target: Path, history: History, journal: dict[str, object]
) -> list[Batch]:
    """Reconcile every intermediate cut with the final authorized Journal."""
    remaining = sorted(
        (
            event
            for event in map(record, items(journal["events"]))
            if record(record(event["observation"])["payload"])["kind"]
            in ("operation", "mutation")
        ),
        key=lambda row: int(text(row["position"])),
    )
    groups: list[Batch] = []
    for i, frame in enumerate(ingestion_requests(history)):
        path = target / f"batch-{i}.json"
        cut = read(path)
        added = integer(cut["add_finished_ns"])
        observed = integer(cut["snapshot_ns"])
        through = int(text(cut["through"]))
        events = list(map(record, items(cut["events"])))
        if (
            not events
            or remaining[: len(events)] != events
            or not int(text(events[-1]["position"]))
            <= through
            <= int(text(journal["through"]))
            or not 0 < added <= observed
            or (groups and added < groups[-1].added_ns)
        ):
            raise ValueError("A timed group differs from the final history")
        groups.append(Batch(path, added, observed, read_batch(events, frame)))
        del remaining[: len(events)]
    if remaining or not groups:
        raise ValueError("Incomplete ingestion history")
    return groups


def _submission(
    run: dict[str, object],
    journal: dict[str, object],
    records: dict[str, str],
    source: str,
) -> str:
    """Join one submission to a unique observed write in the disposable scope.

    The sole writer in this run performs all adds before the first question.
    Repeated native IDs or changed text are ambiguous. This check makes no
    claim about a current head or the exact revision of an arbitrary hit.
    """
    fragment, _ = verified_input(journal, run, records)
    (search,) = map(record, items(record(run["recalls"])["searches"]))
    hit = record(items(search["hits"])[integer(fragment["position"])])
    native = text(hit["native_id"])
    _, submitted = exposure(run, native, records[native])
    if search["source_id"] != source or submitted != [fragment["position"]]:
        raise ValueError("Missing or ambiguous submitted occurrence")
    return native


def verify(
    root: Path, workload: Path, plan: Path
) -> tuple[History, list[Batch], list[Task]]:
    """Require the same history, ordered questions and one finite capture."""
    target = root / "origin"
    profile, tasks, frozen = (
        read(root / "profile.json"),
        read(target / "tasks.json"),
        read(plan),
    )
    history, task = read_prepared(workload)
    if (
        task is not None
        or not digest(workload)
        == frozen["history_sha256"]
        == profile["workload"]
        or not digest(plan) == tasks["plan_sha256"] == profile["plan"]
    ):
        raise ValueError("The approved replay plan changed")
    journal = delivered_journal(target)
    batches = _batches(target, history, journal)
    claims = [c for group in batches for c in group.claims]
    records = {text(c.references["native_id"]): c.stored for c in claims}
    if len(records) != len(claims):
        raise ValueError("Repeated record identity requires revision proof")
    (source,) = {text(c.references["source_id"]) for c in claims}
    starts = {
        record(event["observation"])["run_id"]
        for event in map(record, items(journal["events"]))
        if record(record(event["observation"])["payload"])["kind"]
        == "task_started"
    }
    rows: list[Task] = []
    for (delay, question), saved in zip(
        schedule(frozen["tasks"]),
        map(record, items(tasks["tasks"])),
        strict=True,
    ):
        run = record(saved["run"])
        due = batches[-1].added_ns + delay * 1_000_000_000
        launched = integer(saved["started_ns"])
        (search,) = map(record, items(record(run["recalls"])["searches"]))
        answer = text(saved["answer"])
        if (
            saved["run_id"] not in starts
            or saved["run_id"] != run["run_id"]
            or question != saved["question"]
            or search["query"] != question
            or record(run["result"])["output"] != answer
            or launched < due
            or (rows and rows[-1].started_ns >= launched)
        ):
            raise ValueError("Different task or invalid start time")
        starts.remove(saved["run_id"])
        rows.append(
            Task(
                question,
                answer,
                due,
                launched,
                _submission(run, journal, records, source),
            )
        )
    if starts:
        raise ValueError("Unexpected tasks in the capture")
    return history, batches, rows
