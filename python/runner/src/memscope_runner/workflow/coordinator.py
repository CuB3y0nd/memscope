"""Drain enrolled checks while the application continues accepting work."""

import logging
import traceback
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from memscope_runner.fields import text
from memscope_runner.worker import WORKER, dispatch, read, save_private
from memscope_runner.workflow import Owner, Row
from memscope_runner.workflow.planning import Plan, investigate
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
    owner: Owner, root: Path, approval: Row, done: Event, cancel: Event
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
            if not finished and not screening.due():
                done.wait(1)
                continue
            count = screening.drain(
                lambda write, result: waiting.append((write, result)),
                cancel=cancel,
            )
            for write, result in waiting:
                if cancel.is_set():
                    return []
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
                            if not (branch / "proposal.json").is_file()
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
            waiting.clear()
            if finished and not count and not cancel.is_set():
                save_private(
                    root / "coverage.json", {"checked": screening.results}
                )
                unfinished.pop_all()
                return ready
            if not count:
                done.wait(1)
    return []
