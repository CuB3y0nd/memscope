"""Explicit development screening of original observations, away from the app."""

import json
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns

from benchmarks.evaluators.fidelity.screen import Screening, decisions, screen
from benchmarks.evaluators.journal import save_private
from benchmarks.inputs.json_fields import items, record
from runner.discovery.batch import read_batch
from runner.probes.plan import digest, read
from runner.probes.source import ObservedClaim


def screen_key(claims: list[ObservedClaim], model: str) -> str:
    """Pin each occurrence, complete input and native version in order."""
    raw = json.dumps([model, [asdict(c) for c in claims]], sort_keys=True)
    return sha256(raw.encode()).hexdigest()


def check_screen(
    path: Path, claims: list[ObservedClaim], model: str
) -> Screening:
    """Rebuild the partition only for the exact original request."""
    receipt = read(path)
    usage = record(receipt["usage"])
    if (
        receipt["request"] != screen_key(claims, model)
        or receipt["model"] != model
        or usage["requested_model"] != model
        or usage["reasoning"] != "medium"
    ):
        raise ValueError("Different write set or model")
    return decisions(
        record(receipt["decision"]),
        writes=len(claims),
        turns=len(claims[0].turns),
    )


def review(claim: ObservedClaim, model: str, output: Path) -> None:
    """Review one claim without passing the flag, its citations or another write.

    The same interface is used for the independent audit after dispatch.
    Failure retains any metered decision, without recording a confirmation.
    """
    start = monotonic_ns()
    try:
        answer = claim.review(model, output, offline=False)
        result = {"verdict": answer["verdict"], "receipt": digest(output)}
    except (ValueError, KeyError, subprocess.TimeoutExpired) as error:
        result = {"failure": type(error).__name__}
    save_private(
        output.with_suffix(".time.json"),
        {**result, "started_ns": start, "finished_ns": monotonic_ns()},
    )


def inspect(
    batch: Path,
    frame: dict[str, object],
    directory: Path,
    model: str,
    reviewer: str,
    pool: ThreadPoolExecutor,
) -> list[Future[None]]:
    """Screen one original add and dispatch only independent confirmations.

    No query, answer, task schedule or corrected copy enters the screen.
    Write a terminal receipt even for a gap, leaving failures visible to
    the offline report. Library or storage errors stop the experiment.
    """
    directory.mkdir(mode=0o700)
    start = monotonic_ns()
    mark: dict[str, object] = {"batch": digest(batch), "started_ns": start}
    pending: list[Future[None]] = []
    try:
        claims = read_batch(
            list(map(record, items(read(batch)["events"]))), frame
        )
        mark["writes"] = len(claims)
        if claims:
            answer, usage = screen(
                claims[0].inputs(), [c.stored for c in claims], model
            )
            out = directory / "screen.json"
            save_private(
                out,
                {
                    "model": model,
                    "request": screen_key(claims, model),
                    "decision": answer,
                    "usage": usage,
                },
            )
            flags = check_screen(out, claims, model)
            mark["receipt"] = digest(out)
            mark["finished_ns"] = monotonic_ns()
            for i, citations in flags.items():
                if citations:
                    pending.append(
                        pool.submit(
                            review,
                            claims[i],
                            reviewer,
                            directory / f"review-{i}.json",
                        )
                    )
    except (KeyError, ValueError, subprocess.TimeoutExpired) as error:
        mark["failure"] = type(error).__name__
    mark.setdefault("finished_ns", monotonic_ns())
    save_private(directory / "status.json", mark)
    return pending
