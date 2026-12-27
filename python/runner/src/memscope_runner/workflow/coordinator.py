"""Drain enrolled checks while the application continues accepting work."""

import logging
import traceback
from collections import deque
from collections.abc import Callable, Sequence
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
    approvals: Sequence[Row],
    done: Event,
    cancel: Event,
    *,
    wait_for_preparation: bool = False,
    on_publication: Callable[[Row], None] | None = None,
) -> list[Candidate]:
    """Coalesce arrivals up to a bounded wait and finish draining on shutdown.

    Only an enrolled check may start an investigation. New writes never wait
    for a provider. A rejection leaves the original Finding intact and does
    not stop independent branches. Core serializes spending and rejects a
    new dispatch when a preceding receipt is missing.
    """
    screenings = [Screening(owner, root, approval) for approval in approvals]
    next_turn = deque(screenings)
    waiting: list[tuple[PendingWrite, Row]] = []
    ready: list[Candidate] = []

    def on_finding(write: PendingWrite, result: Row) -> None:
        if on_publication is not None:
            finding = finding_for_write(owner, write, result)
            if finding is not None:
                on_publication(finding)
        waiting.append((write, result))

    def screen_due() -> int:
        # Drain at most one batch before an investigation can use the slot.
        for _ in range(len(next_turn)):
            if cancel.is_set():
                break
            screening = next_turn[0]
            next_turn.rotate(-1)
            if done.is_set() or screening.due():
                if count := screening.drain(on_finding, cancel=cancel):
                    return count
        return 0

    # A reviewed proposal still depends on a usable checkpoint. Hand off
    # only after capture succeeds. An aborted intake must not leave any
    # earlier proposal waiting indefinitely for its comparison.
    with ExitStack() as unfinished:
        while not cancel.is_set():
            finished = done.is_set()
            count = screen_due()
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
                    plan = investigate(
                        owner,
                        branch,
                        write,
                        result,
                        cancel,
                        before_follow_up=screen_due,
                    )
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
                break
            else:
                if (
                    finished
                    and not count
                    and not cancel.is_set()
                    and (not waiting or ready)
                ):
                    save_private(
                        root / "coverage.json",
                        {
                            "checked": [
                                result
                                for screening in screenings
                                for result in screening.results
                            ]
                        },
                    )
                    unfinished.pop_all()
                    return ready
                if not count:
                    if finished:
                        cancel.wait(1)
                    else:
                        done.wait(1)
    return []
