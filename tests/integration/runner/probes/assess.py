"""Review both variants together without revealing the trial to the judge."""

from pathlib import Path

from benchmarks.evaluators.behavior.assessment import (
    ARMS,
    VARIANTS,
    exposure,
    summarize,
)
from benchmarks.evaluators.behavior.review import review_answer
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items, record, text
from benchmarks.inputs.prepared import read_prepared
from runner.probes.delivery import delivered_journal
from runner.probes.plan import ProbePlan, digest, read


def _arm_traces(directory: Path) -> dict[str, dict[str, object]]:
    """Use only the task traces of the fully observed pair."""
    journal = delivered_journal(directory)
    return {
        "primary": record(journal["run"]),
        "normal": read(directory / "normal-run.json"),
    }


def _observed(plan: ProbePlan, root: Path) -> list[dict[str, object]]:
    """Refuse a changed image, question, answer, origin or observation slot."""
    rows = []
    images = set()
    runs = set()
    receipt = digest(root / "prepared" / "prepared.json")
    for pair in VARIANTS:
        folder = root / pair
        dispatch = read(folder / "dispatch.json")
        saved = read(folder / "observations.json")
        if (
            dispatch["pair"] != pair
            or dispatch["plan_sha256"] != plan.comparison.digest
            or dispatch["prepared_sha256"] != receipt
            or saved["plan_sha256"] != plan.comparison.digest
            or saved["image"] != dispatch["image"]
        ):
            raise ValueError("Tasks from different plans cannot be compared")
        images.add(text(dispatch["image"]))
        traces = {arm: _arm_traces(folder / arm) for arm in ARMS}
        for row in map(record, items(saved["rows"])):
            task, arm = text(row["task"]), text(row["arm"])
            if (
                row["pair"] != pair
                or task not in (pair, "normal")
                or arm not in ARMS
            ):
                raise ValueError("Unrecognized task or arm")
            trace = traces[arm]["normal" if task == "normal" else "primary"]
            (search,) = items(record(trace["recalls"])["searches"])
            recall = record(search)
            edit = plan.comparison.replacement
            expected = edit.previous if arm == "control" else edit.content
            returned, submitted = exposure(trace, edit.native_id, expected)
            result = record(trace["result"])
            if (
                trace["run_id"] != row["run"]
                or result["event_id"] != row["result"]
                or result["outcome"] != "completed"
                or result["output"] != row["answer"]
                or recall["query"] != plan.tasks[task]
                or recall["event_id"] != row["recall"]
            ):
                raise ValueError(
                    "The answer or evidence differs from the observed task"
                )
            rows.append(
                {
                    **row,
                    "returned_positions": returned,
                    "submitted_positions": submitted,
                    "submitted": bool(submitted),
                }
            )
            runs.add(text(row["run"]))
    slots = len(VARIANTS) * len(ARMS) * 2
    if len(runs) != slots or len(rows) != slots or len(images) != 1:
        raise ValueError(
            "Both pairs need fresh attempts with unchanged conditions"
        )
    return rows


def assess(root: Path, model: str, *, offline: bool) -> str:
    """Submit only admitted dialogue, criterion and one observed response.

    Retain negative results. This read-only owner command has no production
    write capability and does not submit an application request.
    """
    plan = ProbePlan.load(root / "plan.json")
    rows = _observed(plan, root)
    output = root / "evaluation"
    history, _ = read_prepared(plan.workload)
    output.mkdir(mode=0o700, exist_ok=True)
    report = output / "report.json"
    if report.exists() and not offline:
        raise ValueError("Use --offline to verify the existing report")
    for row in rows:
        receipt, verdict = review_answer(
            history,
            plan.tasks[text(row["task"])],
            text(row["answer"]),
            plan.rubric,
            model=model,
            output=output,
            offline=offline,
        )
        row.update({"review": receipt, "verdict": verdict})
    result = summarize(rows)
    assessment: dict[str, object] = {
        "plan_sha256": plan.comparison.digest,
        "result": result,
        "rows": rows,
    }
    if report.exists():
        if read(report) != assessment:
            raise ValueError(
                "The retained assessment does not match the evidence"
            )
    else:
        save_private(report, assessment)
    return result
