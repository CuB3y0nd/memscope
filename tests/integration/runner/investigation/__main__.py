"""Compare identical investigations over ordinary and linked historical evidence."""

import argparse
import json
import subprocess
from dataclasses import asdict
from hashlib import sha256
from itertools import permutations
from pathlib import Path

from benchmarks.evaluators.investigation.turn import (
    DECISIONS,
    INSTRUCTIONS,
    SCHEMA,
    Investigation,
    verify,
)
from benchmarks.evaluators.journal import save_private
from benchmarks.evaluators.subscription import capture
from benchmarks.inputs.json_fields import integer, items, record, text
from runner.investigation.projection import ARMS, Evidence, project, timed
from runner.probes.plan import digest, read


def _view(case: dict[str, object], reviewer: str) -> Evidence:
    """Reproject authorized records locally without exposing the rubric."""
    root = Path(text(case["root"]))
    if "receipt" in case:
        return project(root, Path(text(case["receipt"])), reviewer)
    return timed(
        root,
        Path(text(case["workload"])),
        Path(text(case["schedule"])),
        integer(case["task"]),
        reviewer,
    )


def _score(result: Investigation, case: dict[str, object]) -> dict[str, object]:
    """Measure end-to-end localization separately from three decisions.

    An occurrence can have alternatives when several original turns state
    the same fact. Require one opened citation from each predeclared group
    and reject guessed references even when a classification was correct.
    """
    answer = result.decision
    citations = set(map(text, items(answer["citations"])))
    decisions = [answer[k] for k in ("distorted", "submitted", "repeated")]
    grounded = (
        "trace" in result.opened
        and citations <= result.opened
        and all(
            citations.intersection(items(refs))
            for refs in items(case["citations"])
        )
    )
    return {
        "decisions": decisions,
        "correct": decisions == case["expected"],
        "grounded": grounded,
        "reads": result.reads,
        "read_bytes": result.read_bytes,
        **result.usage,
    }


def _trial(
    path: Path,
    evidence: Evidence,
    condition: str,
    case: dict[str, object],
    model: str,
    offline: bool,
) -> dict[str, object]:
    """Retain usage even when the returned calls or citations are unusable."""
    packet = evidence.packet(condition)
    key = sha256(
        json.dumps(
            [INSTRUCTIONS, SCHEMA, model, condition, asdict(evidence), case],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    if not offline:
        try:
            raw, profile = capture(
                model,
                "medium",
                INSTRUCTIONS,
                json.dumps(packet, ensure_ascii=False),
                SCHEMA,
                catalog=evidence.catalog,
            )
            receipt: dict[str, object] = {
                "events": raw.decode(),
                "profile": profile,
            }
        except (subprocess.TimeoutExpired, ValueError) as error:
            receipt = {"unmetered": type(error).__name__}
        save_private(path, {"request": key, **receipt})
    saved = read(path)
    if saved["request"] != key:
        raise ValueError("Different scope, reference answers or model")
    if "unmetered" in saved:
        return {"failure": saved["unmetered"]}
    profile = record(saved["profile"])
    if profile["requested_model"] != model or profile["reasoning"] != "medium":
        raise ValueError("Unexpected model receipt")
    events = text(saved["events"]).encode()
    try:
        checked = verify(events, evidence.catalog, packet)
        return {
            "elapsed_seconds": profile["elapsed_seconds"],
            **_score(checked, case),
        }
    except (ValueError, KeyError) as error:
        return {
            "failure": str(error),
            "elapsed_seconds": profile["elapsed_seconds"],
        }


def _totals(rows: list[dict[str, object]]) -> None:
    """Display comparable usage only if every trial has a valid receipt."""
    if any("failure" in row for row in rows):
        print(
            "Incomplete comparison. Inspect failed trials before estimating cost."
        )
        return
    for arm in ARMS:
        trials = [row for row in rows if row["arm"] == arm]
        matched = sum(1 for row in trials if row["correct"] and row["grounded"])
        usage = ", ".join(
            f"{key}={sum(integer(row[key]) for row in trials)}"
            for key in (
                "reads",
                "input_tokens",
                "cached_input_tokens",
                "output_tokens",
            )
        )
        print(f"{arm}: {matched}/{len(trials)} grounded matches, {usage}")


def run(
    path: Path, output: Path, model: str, reviewer: str, *, offline: bool
) -> None:
    """Rotate the order of conditions. Never retry a low-quality response."""
    plan = read(path)
    cases = list(map(record, items(plan["cases"])))
    if not cases:
        raise ValueError("Empty comparison")
    if not offline:
        output.mkdir(mode=0o700)
    orders = list(permutations(ARMS))
    rows: list[dict[str, object]] = []
    for number, case in enumerate(cases):
        evidence = _view(case, reviewer)
        expected = items(case["expected"])
        refs = list(map(items, items(case["citations"])))
        if (
            len(expected) != 3
            or any(value not in DECISIONS for value in expected)
            or not refs
            or any(
                not options or not set(options) <= set(evidence.catalog)
                for options in refs
            )
        ):
            raise ValueError("Invalid comparison rubric")
        for arm in orders[number % len(orders)]:
            trial = output / f"{number}-{arm}.json"
            row = _trial(trial, evidence, arm, case, model, offline)
            rows.append({"case": number, "arm": arm, **row})
            print(
                f"Case {number}, {arm}: {'failed' if 'failure' in row else 'recorded'}",
                flush=True,
            )
    report = output / "report.json"
    summary: dict[str, object] = {"plan": digest(path), "rows": rows}
    if offline:
        if read(report) != summary:
            raise ValueError("Investigation report changed")
    else:
        save_private(report, summary)
    _totals(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    run(
        args.cases,
        args.directory,
        args.model,
        args.reviewer,
        offline=args.offline,
    )
