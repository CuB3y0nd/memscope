"""Drain enrolled checks while the application continues accepting work."""

import logging
import traceback
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from memscope_runner.fields import record, text
from memscope_runner.worker import WORKER, dispatch, read, save_private
from memscope_runner.workflow import Owner, Row
from memscope_runner.workflow.planning import (
    Plan,
    finding_for_write,
    investigate,
)
from memscope_runner.workflow.screening import PendingWrite, Screening


@dataclass(frozen=True)
class Candidate:
    """One independently investigated branch ready for a sealed checkpoint."""

    directory: Path
    plan: Plan


def interrupt(owner: Owner, branch: Path) -> None:
    """Close just the current branch. Never pass exceptions into public evidence."""
    if not (branch / "finding.json").is_file():
        return
    try:
        finding = read(branch / "finding.json")
        dispatch(
            WORKER,
            "interrupt",
            {key: finding[key] for key in ("id", "revision")},
            database=owner.database,
        )
    except Exception:
        # A revoked grant may have also made the progress record unavailable.
        logging.exception("Could not record an investigation interruption")


def monitor(
    owner: Owner,
    root: Path,
    approval: Row,
    done: Event,
    cancel: Event,
    *,
    wait_for_preparation: bool = False,
) -> list[Candidate]:
    """Coalesce arrivals up to a bounded wait and finish draining on shutdown.

    Only an enrolled check may start an investigation. New writes never wait
    for a provider. A rejection leaves the original Finding intact and does
    not stop independent branches. Core serializes spending and rejects a
    new dispatch when a preceding receipt is missing.
    """
    screening = Screening(owner, root, approval)
    waiting: list[tuple[PendingWrite, Row]] = []
    ready: list[Candidate] = []

    # A reviewed proposal still depends on a usable checkpoint. Hand off
    # only after capture succeeds. An aborted intake must not leave any
    # earlier proposal waiting indefinitely for its comparison.
    with ExitStack() as unfinished:
        while not cancel.is_set():
            finished = done.is_set()
            due = finished or screening.due()
            if not due and not waiting:
                done.wait(1)
                continue
            count = (
                screening.drain(
                    lambda write, result: waiting.append((write, result)),
                    cancel=cancel,
                )
                if due
                else 0
            )
            for write, result in waiting[:]:
                if cancel.is_set():
                    return []
                if wait_for_preparation:
                    finding = finding_for_write(owner, write, result)
                    if finding is None:
                        waiting.remove((write, result))
                        continue
                    progress = finding.get("investigation")
                    if (
                        progress is None
                        or record(progress)["stage"] != "prepared"
                    ):
                        continue
                waiting.remove((write, result))
                branch = root / f"finding-{text(result['check_id'])}"
                branch.mkdir(mode=0o700)
                try:
                    plan = investigate(owner, branch, write, result, cancel)
                except Exception as error:
                    interrupt(owner, branch)
                    save_private(
                        branch / "failure.json",
                        {
                            "stage": "investigation"
                            if not any(branch.glob("proposal-*.json"))
                            else "review",
                            "detail": "".join(
                                traceback.format_exception(error)
                            ),
                        },
                    )
                else:
                    if plan is not None:
                        unfinished.callback(interrupt, owner, branch)
                        ready.append(Candidate(branch, plan))
            if (
                finished
                and not count
                and not cancel.is_set()
                and (not waiting or ready)
            ):
                save_private(
                    root / "coverage.json", {"checked": screening.results}
                )
                unfinished.pop_all()
                return ready
            if not count:
                cancel.wait(1)
    return []
