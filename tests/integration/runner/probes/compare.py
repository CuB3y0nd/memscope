"""Replay a frozen neutral task and control from each verified native copy."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from backends.mem0.suite.snapshots.paired import PairedSnapshot
from benchmark_agent.model.inventory import verify_models
from benchmark_agent.model.prompt import MEMORY_PREFIX

from benchmarks.evaluators.behavior.assessment import ARMS, VARIANTS
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items, record, text
from runner.experiments.attempt import TaskAttempt, execute, owner_connection
from runner.model import build_reference_image
from runner.probes.plan import ProbePlan, digest, read
from runner.restored.acceptance import comparison_journals

_DATABASES = ("MEMSCOPE_EVALUATION_DATABASE", "MEMSCOPE_RESTORED_DATABASE")


def checkpoints(
    plan: ProbePlan, prepared: Path, pair: str
) -> tuple[TaskAttempt, TaskAttempt]:
    """Reject an unmatched edit receipt or a different restored workload."""
    receipt = read(prepared / "prepared.json")
    baseline = plan.comparison.baseline
    events = items(read(prepared / "journal.json")["events"])
    (mutation,) = [
        event
        for event in map(record, events)
        if record(event["observation"])["event_id"] == receipt["mutation_event"]
    ]
    observed = plan.comparison.mutation_reference(
        events, "treatment", text(mutation["source_id"])
    )
    if (
        receipt["arm"] != "treatment"
        or receipt["changed_records"] != 1
        or receipt["mutation_event"] != observed
        or receipt["journal_sha256"] != digest(prepared / "journal.json")
        or receipt["plan_sha256"] != plan.comparison.digest
        or receipt["baseline_sha256"] != baseline.sha256
        or receipt["previous_points_sha256"] != plan.inventory["points_sha256"]
        or receipt["task_entry_points_sha256"]
        == receipt["previous_points_sha256"]
    ):
        raise ValueError("The treatment does not match the frozen plan")
    treatment = PairedSnapshot(
        prepared / "native", text(receipt["treatment_sha256"])
    )
    before = baseline.verified_manifest()
    after = treatment.verified_manifest()
    if any(before[k] != after[k] for k in ("workload", "index", "runtime")):
        raise ValueError("Cannot compare different native profiles")

    def attempt(snapshot: PairedSnapshot, key: str) -> TaskAttempt:
        return TaskAttempt(
            snapshot,
            text(plan.inventory["workload_sha256"]),
            len(record(plan.inventory["records"])),
            text(receipt[key]),
            plan.tasks[pair],
            plan.tasks["normal"],
        )

    return (
        attempt(baseline, "previous_points_sha256"),
        attempt(treatment, "task_entry_points_sha256"),
    )


def request_without_memory(
    request: dict[str, object], memory: str
) -> dict[str, object]:
    """Mask only the Benchmark Agent's single verbatim memory message.

    Matching a suffix could silently accept an extra instruction or a
    different speaker. Verify the actual role and full message first.
    """
    messages = items(request["messages"]).copy()
    expected = {"role": "user", "content": MEMORY_PREFIX + memory}
    if not memory or len(messages) < 2 or messages[-2] != expected:
        raise ValueError("The submitted message differs from the memory")
    messages[-2] = {"role": "user", "content": MEMORY_PREFIX}
    return {**request, "messages": messages}


def compare(
    port: int, plan: ProbePlan, prepared: Path, pair: str, output: Path
) -> None:
    """Dispatch only questions, verify exposure and retain all observed answers."""
    attempts = checkpoints(plan, prepared, pair)
    if verify_models(f"http://127.0.0.1:{port}/v1") != plan.inventory["models"]:
        raise ValueError("The frozen model inventory changed")
    journals = comparison_journals()
    output.mkdir(mode=0o700)
    rows: list[dict[str, object]] = []
    prompts: dict[str, dict[str, object]] = {}
    seen: set[str] = set()
    producers: set[str] = set()
    with TemporaryDirectory(prefix="probe-") as directory:
        scratch = Path(directory)
        image = build_reference_image(scratch)
        save_private(
            output / "dispatch.json",
            {
                "plan_sha256": plan.comparison.digest,
                "prepared_sha256": digest(prepared / "prepared.json"),
                "image": image,
                "pair": pair,
            },
        )
        for arm, attempt, journal, database in zip(
            ARMS, attempts, journals, _DATABASES, strict=True
        ):
            destination = output / arm
            destination.mkdir(mode=0o700)
            path = destination / "journal.json"
            with owner_connection(database):
                runs, _, _ = execute(
                    attempt,
                    arm,
                    image,
                    scratch,
                    journal,
                    port,
                    path,
                    (uuid4().hex, uuid4().hex),
                )
            active = set().union(*(run.producer_ids for run in runs))
            if active & producers:
                raise ValueError("The two arms shared an evidence producer")
            producers.update(active)
            traces = (
                record(read(path)["run"]),
                read(destination / "normal-run.json"),
            )
            for task, captured, trace in zip(
                (pair, "normal"), runs, traces, strict=True
            ):
                if captured.run_id in seen:
                    raise ValueError("Repeated task execution identity")
                seen.add(captured.run_id)
                (search,) = items(record(trace["recalls"])["searches"])
                hit = record(items(record(search)["hits"])[0])
                prompt = request_without_memory(
                    captured.model_request, text(hit["text"])
                )
                if prompts.setdefault(task, prompt) != prompt:
                    raise ValueError(
                        "Non-memory model inputs changed between arms"
                    )
                rows.append(
                    {
                        "task": task,
                        "arm": arm,
                        "pair": pair,
                        "run": captured.run_id,
                        "result": captured.result_event_id,
                        "recall": record(search)["event_id"],
                        "answer": captured.answer,
                    }
                )
        save_private(
            output / "observations.json",
            {
                "plan_sha256": plan.comparison.digest,
                "image": image,
                "rows": rows,
            },
        )


def main() -> None:
    """Run a single independent pair in two newly provisioned Journals."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("plan", type=Path)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("pair", choices=VARIANTS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compare(
        args.port,
        ProbePlan.load(args.plan),
        args.prepared,
        args.pair,
        args.output,
    )


if __name__ == "__main__":
    main()
