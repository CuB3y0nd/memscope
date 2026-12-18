"""Request an independent candidate from an explicit Codex subscription run."""

from dataclasses import dataclass
from typing import Literal

from benchmarks.evaluators.providers.codex import request_json
from benchmarks.evaluators.semantic.prompt import SCHEMA, SYSTEM, predicate_text
from benchmarks.evaluators.semantic.shared_entailment import (
    INSTRUCTIONS,
    RESPONSE_SCHEMA,
    REVIEW_GUIDANCE,
    Candidate,
    candidates,
    encode,
)
from benchmarks.evaluators.semantic.terra import MODEL
from benchmarks.inputs.json_fields import items, record

MAX_INPUT_BYTES = 128 * 1024
_TURN_SECONDS = 90
_SCHEMA = {
    **SCHEMA,
    "properties": {**record(SCHEMA["properties"]), "basis": {"type": "string"}},
    "required": [*items(SCHEMA["required"]), "basis"],
}


class InvalidCandidate(ValueError):
    """A metered turn whose response cannot supply a candidate."""

    def __init__(self, reason: str, usage: dict[str, object]) -> None:
        """Retain the reported usage for the unsuccessful turn."""
        super().__init__(reason)
        self.usage = usage


@dataclass(frozen=True)
class CodexSubscriptionReview:
    """Use one fresh tool-disabled Terra turn for each exact predicate."""

    reasoning: Literal["low", "medium"] = "low"

    def decide(self, predicate: object) -> tuple[object, dict[str, object]]:
        """Send only the predicate, check the output boundary and retain usage."""
        evidence, _ = predicate_text(predicate, max_bytes=MAX_INPUT_BYTES)
        response, usage = self._turn(
            evidence,
            SYSTEM + REVIEW_GUIDANCE,
            _SCHEMA,
        )
        basis = response.pop("basis", None)
        if (
            not isinstance(basis, str)
            or not basis.strip()
            or len(basis.encode()) > 2048
        ):
            raise InvalidCandidate(
                "Codex did not supply a bounded basis", usage
            )
        return response, {**usage, "basis": basis}

    def decide_shared(
        self, premises: tuple[str, ...], claims: tuple[str, ...]
    ) -> tuple[tuple[Candidate, ...], dict[str, object]]:
        """Evaluate a bounded set of claims with an exact shared extraction input."""
        response, usage = self._turn(
            encode(premises, claims), INSTRUCTIONS, RESPONSE_SCHEMA
        )
        try:
            decisions = candidates(
                response, slots=len(premises), count=len(claims)
            )
        except ValueError as error:
            raise InvalidCandidate(str(error), usage) from error
        return decisions, usage

    def _turn(
        self, evidence: str, instructions_text: str, output_schema: object
    ) -> tuple[dict[str, object], dict[str, object]]:
        """Run the existing isolated provider turn on bounded evidence."""
        if len(evidence.encode("utf-8")) > MAX_INPUT_BYTES:
            raise ValueError("The evaluation input exceeds its byte limit")
        return request_json(
            "Evaluate the following entailment data.\n" + evidence,
            instructions_text,
            output_schema,
            model=MODEL,
            reasoning=self.reasoning,
            timeout=_TURN_SECONDS,
        )
