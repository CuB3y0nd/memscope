"""Review a single frozen predicate using the approved Terra profile."""

from dataclasses import dataclass
from typing import Literal

from benchmarks.evaluators.semantic.prompt import SCHEMA, SYSTEM, predicate_text
from benchmarks.evaluators.semantic.subscription import (
    MAX_INPUT_BYTES as MAX_INPUT_BYTES,
)
from benchmarks.evaluators.semantic.subscription import run_turn
from benchmarks.evaluators.semantic.terra import MODEL
from benchmarks.inputs.json_fields import items, record, text

_SCHEMA = {
    **SCHEMA,
    "properties": {**record(SCHEMA["properties"]), "basis": {"type": "string"}},
    "required": [*items(SCHEMA["required"]), "basis"],
}


@dataclass(frozen=True)
class CodexSubscriptionReview:
    """Use one fresh tool-disabled Terra turn for each exact predicate."""

    reasoning: Literal["low", "medium"] = "low"

    def decide(self, predicate: object) -> tuple[object, dict[str, object]]:
        """Send only the predicate, check the output boundary and retain usage."""
        evidence, _ = predicate_text(predicate, max_bytes=MAX_INPUT_BYTES)
        decision, usage = run_turn(
            MODEL,
            self.reasoning,
            SYSTEM
            + " Include a one- or two-sentence basis. For the least-supported "
            "assertion, identify the subject it attaches to in the written "
            "claim and the subject it attaches to in the source. A condition "
            "about a different person or entity cannot support that written "
            "assertion. Check the full claim, then use the supplied output schema.",
            "Evaluate the following entailment data.\n" + evidence,
            _SCHEMA,
        )
        basis = text(decision.pop("basis"))
        if not basis.strip() or len(basis.encode()) > 2048:
            raise ValueError("Codex did not supply a bounded basis")
        return decision, {**usage, "basis": basis}
