"""Owner-side verification slots for restored comparisons and fresh checks."""

import json
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from memscope_runner.fields import items, record, text
from memscope_runner.worker import check
from memscope_runner.workflow.concerns import ANSWER_PREFIX

from benchmarks.runner.restored.verification import IncompleteCapture

REPAIR_RECORD_PREFIX = "MemScope repair record\n"
REPAIR_CRITERIA_PREFIX = "MemScope repair criteria\n"


def qualifies_repair(outcome: object) -> bool:
    """Recognize the two Core outcomes eligible for owner approval."""
    return outcome in ("passed", "state_correction_verified")


def approve_preset(
    binary: Path,
    preset: str,
    source: str,
    *,
    name: str | None = None,
    private: bool = False,
    continuous: bool = False,
    investigate: bool = False,
) -> dict[str, object]:
    """Register one owner-selected check on its exact observation source."""
    return check(
        binary,
        "approve",
        data={
            "request_id": str(uuid4()),
            "preset": preset,
            "name": name
            if name is not None
            else preset.replace("_", " ").capitalize(),
            "question": {"kind": "preset"},
            "source_id": source,
            "mode": "continuous" if continuous else "selected",
            "investigation": {
                "trigger": "on_confirmed_violation"
                if investigate
                else "manual",
                "initial_evidence": ["stored_memory", "source_message"]
                if preset == "source_fidelity"
                else ["stored_memory", "source_message", "previous_memory"]
                if preset == "state_transition"
                else [],
            },
            "private": private,
            "attestation_allowed": private,
        },
    )


@dataclass(frozen=True)
class VerificationSlot:
    """Approve a question and independent input before any Target dispatch."""

    approval: dict[str, object]
    data: dict[str, object]
    reference: tuple[str, ...]

    @classmethod
    def approve(
        cls,
        binary: Path,
        preset: str,
        source: str,
        reference: list[str],
        provenance: dict[str, object] | None,
    ) -> "VerificationSlot":
        """Freeze the exact approved source excerpt and independent expectation."""
        # Standalone calibration controls have no publishable source.
        private = provenance is None
        approval = approve_preset(binary, preset, source, private=private)
        data = check(
            binary,
            "freeze_reference",
            data={
                "public": not private,
                "check": approval,
                "texts": reference,
                "source": provenance
                if provenance is not None
                else {
                    "kind": "Attestation",
                    "note": "Independent private calibration control.",
                },
            },
        )
        return cls(approval, data, tuple(reference))

    def plan(self) -> dict[str, object]:
        """Bind the approved revisions without copying reference bodies."""
        return {"check": self.approval, "reference": self.data}

    def pending(
        self, binary: Path, subject: dict[str, object], actual: str | list[str]
    ) -> tuple[dict[str, object], dict[str, object]]:
        """Verify that Core selects the exact observed and approved operands."""
        registration = check(
            binary,
            "run",
            data={
                "check": self.approval,
                "subject": subject,
                "reference": {"kind": "Reuse", "data": self.data},
                "expected_input": None,
                "confirm_applicability": True,
                "request_id": str(uuid4()),
            },
        )
        if registration["status"] != "pending":
            raise IncompleteCapture(
                "The observed subject could not enter independent review"
            )
        pending = check(binary, "pending", text(registration["job_id"]))
        predicates = list(map(record, items(pending["requests"])))
        repair_answer = len(self.reference) == 2 and self.reference[
            1
        ].startswith(ANSWER_PREFIX)
        state_refs = self.reference[::2]
        repair_state = (
            len(self.reference) >= 2
            and len(self.reference) % 2 == 0
            and all(
                criteria.startswith(REPAIR_CRITERIA_PREFIX)
                and selector.startswith(REPAIR_RECORD_PREFIX)
                for criteria, selector in zip(
                    state_refs, self.reference[1::2], strict=True
                )
            )
        )
        matches_actual = all(
            predicate["actual"] == actual for predicate in predicates
        )
        if repair_answer:
            # Core resolves the exact approved data revision and seals its
            # projections. Every predicate must still use the same question.
            approved_evidence = len(predicates) > 1 and all(
                items(predicate["evidence"])[:1] == [self.reference[0]]
                for predicate in predicates
            )
        elif repair_state:
            # Each block must keep the body and obligations of its own approved record.
            approved_evidence = isinstance(actual, list) and _state_operands(
                state_refs, predicates, actual
            )
            matches_actual = approved_evidence
        else:
            reference = self.reference
            if len(reference) == 2 and reference[1].startswith(
                REPAIR_RECORD_PREFIX
            ):
                # The selector is resolved against the snapshot by Core.
                reference = reference[:1]
            approved_evidence = len(predicates) == 1 and predicates[0][
                "evidence"
            ] == list(reference)
        if (
            pending["subject"] != subject
            or pending["check"] != self.approval
            or pending["data"] != self.data
            or not approved_evidence
            or not matches_actual
        ):
            raise ValueError(
                "The check did not select the approved, observed operands"
            )
        return registration, pending


def _state_operands(
    refs: tuple[str, ...],
    predicates: list[dict[str, object]],
    bodies: list[str],
) -> bool:
    """Match qualified state predicates to exact ordered native record bodies."""
    if len(refs) != len(bodies):
        return False
    expected = [
        (role, [body])
        for ref, body in zip(refs, bodies, strict=True)
        for role in (
            ["correction"]
            * len(
                items(
                    record(
                        json.loads(ref.removeprefix(REPAIR_CRITERIA_PREFIX))
                    )["corrections"]
                )
            )
            + ["preservation", "consistency"]
        )
    ]
    return (
        all(predicate["kind"] == "repair_state" for predicate in predicates)
        and [
            (record(predicate["scope"])["role"], predicate["actual"])
            for predicate in predicates
        ]
        == expected
    )
