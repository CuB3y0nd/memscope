"""Owner-side verification slots for restored comparisons and fresh checks."""

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from memscope_runner.fields import items, record, text
from memscope_runner.worker import check

from benchmarks.runner.restored.verification import IncompleteCapture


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
        (predicate,) = map(record, items(pending["requests"]))
        if (
            pending["subject"] != subject
            or pending["check"] != self.approval
            or pending["data"] != self.data
            or predicate["actual"] != actual
            or predicate["evidence"] != list(self.reference)
        ):
            raise ValueError(
                "The check did not select the approved, observed operands"
            )
        return registration, pending
