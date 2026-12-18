"""Plan bounded semantic turns from frozen owner-side source checks."""

import json
from dataclasses import dataclass
from pathlib import Path

from benchmarks.evaluators.fidelity.evidence import verify_source_checks
from benchmarks.evaluators.semantic.codex import MAX_INPUT_BYTES
from benchmarks.evaluators.semantic.prompt import predicate_text
from benchmarks.evaluators.semantic.shared_entailment import (
    MAX_CLAIMS_PER_TURN,
    encode,
)
from benchmarks.inputs.json_fields import items, record, text

_MAX_CHECK_LINE_BYTES = 256 * 1024


@dataclass(frozen=True)
class Check:
    """A frozen write check with its own Core identity and exact predicate."""

    job_id: str
    request_sha256: str
    subject: dict[str, object]
    predicate: dict[str, object]
    claim: str
    approval: dict[str, object]
    through: str


@dataclass(frozen=True)
class Turn:
    """One or more checks that can share their full ordered premises."""

    checks: tuple[Check, ...]
    premises: tuple[str, ...]

    @property
    def claims(self) -> tuple[str, ...]:
        """Return claims in the same order as their private check identities."""
        return tuple(check.claim for check in self.checks)

    def payload(self) -> str:
        """Return the exact serialized evidence, without private identities."""
        if len(self.checks) == 1:
            return predicate_text(
                self.checks[0].predicate, max_bytes=MAX_INPUT_BYTES
            )[0]
        return encode(self.premises, self.claims)


def plan_turns(
    path: Path,
    *,
    max_checks: int | None,
    shared: bool,
    journal: Path | None = None,
) -> tuple[Turn, ...]:
    """Validate the whole input before dispatch and preserve each original slot.

    Share only source-local extraction inputs with equal ordered contents and
    the same approval revision. Groups are subdivided at claim and byte limits.
    An evaluated record is excluded from both routes. If supplied, verify
    the check links against the retained Journal export before any turn.
    """
    turn_groups: dict[
        tuple[str, str, str, str, str, tuple[str, ...]], list[Check]
    ] = {}
    separate: list[Turn] = []
    seen: set[str] = set()
    subjects: set[tuple[str, str]] = set()
    linked_rows: list[dict[str, object]] = []
    with path.open("rb") as source:
        while line := source.readline(_MAX_CHECK_LINE_BYTES + 1):
            if len(line) > _MAX_CHECK_LINE_BYTES or not line.endswith(b"\n"):
                raise ValueError("Expected one bounded check record per line")
            row = record(json.loads(line))
            if journal is not None:
                linked_rows.append(row)
            if row["status"] != "pending":
                continue
            pending = record(row["check"])
            subject = record(pending["subject"])
            if subject != row["subject"] or pending["data"] is not None:
                raise ValueError(
                    "The pending workload does not match its write"
                )
            job = text(pending["job_id"])
            source_id = text(subject["source_id"])
            identity = (source_id, text(subject["event_id"]))
            if job in seen or identity in subjects:
                raise ValueError("Duplicate source-integrity check or subject")
            seen.add(job)
            subjects.add(identity)
            if max_checks is not None and len(seen) > max_checks:
                raise ValueError("The cohort exceeds the approved check count")
            [predicate] = items(pending["requests"])
            request = record(predicate)
            if request["kind"] != "entails":
                raise ValueError(
                    "Source integrity requires the fixed entailment predicate"
                )
            predicate_text(request, max_bytes=MAX_INPUT_BYTES)
            premises = tuple(map(text, items(request["premises"])))
            extraction = text(row["extraction_event_id"])
            check = Check(
                job,
                text(pending["request_sha256"]),
                subject,
                request,
                text(request["claim"]),
                record(pending["check"]),
                text(pending["through"]),
            )
            if shared:
                key = (
                    source_id,
                    extraction,
                    text(check.approval["id"]),
                    text(check.approval["revision"]),
                    check.through,
                    premises,
                )
                turn_groups.setdefault(key, []).append(check)
            else:
                separate.append(Turn((check,), premises))
    if journal is not None:
        verify_source_checks(
            record(json.loads(journal.read_bytes())), linked_rows
        )
    for (*_, premises), checks in turn_groups.items():
        batch: tuple[Check, ...] = ()
        for check in checks:
            proposed = batch + (check,)
            if batch and (
                len(proposed) > MAX_CLAIMS_PER_TURN
                or len(Turn(proposed, premises).payload().encode("utf-8"))
                > MAX_INPUT_BYTES
            ):
                separate.append(Turn(batch, premises))
                batch = (check,)
            else:
                batch = proposed
        separate.append(Turn(batch, premises))
    return tuple(separate)
