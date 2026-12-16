"""Share exact direct sources among independently assessed claims."""

import json
from dataclasses import dataclass

from benchmarks.evaluators.semantic.prompt import SCHEMA, SYSTEM
from benchmarks.evaluators.semantic.review import check_witnesses
from benchmarks.inputs.json_fields import integer, items, record, text

MAX_CLAIMS_PER_TURN = 6
REVIEW_GUIDANCE = (
    " Include a one- or two-sentence basis. For the least-supported assertion, "
    "identify the subject it attaches to in the claim and in the source. "
    "A condition about a different person or entity cannot support that "
    "assertion. Check the full claim, then use the supplied output schema."
)

INSTRUCTIONS = (
    SYSTEM
    + REVIEW_GUIDANCE
    + " All claims use the same ordered premises. Judge every claim separately. "
    "The sibling claims are not evidence for one another. Return exactly one "
    "decision and a short basis per claim, using its supplied index."
)
_DECISION_SCHEMA = {
    **SCHEMA,
    "properties": {
        **record(SCHEMA["properties"]),
        "index": {"type": "integer"},
        "basis": {"type": "string"},
    },
    "required": [*items(SCHEMA["required"]), "index", "basis"],
}
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {"decisions": {"type": "array", "items": _DECISION_SCHEMA}},
    "required": ["decisions"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Candidate:
    """One proposed verdict and evidence basis from a shared-source turn."""

    verdict: str
    witnesses: list[int]
    basis: str


def encode(premises: tuple[str, ...], claims: tuple[str, ...]) -> str:
    """Send the complete ordered premises and only the claims and their indices."""
    if not 1 <= len(claims) <= MAX_CLAIMS_PER_TURN:
        raise ValueError("Invalid number of claims for a shared-source turn")
    return json.dumps(
        {
            "premises": premises,
            "claims": [
                {"index": index, "claim": claim}
                for index, claim in enumerate(claims)
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def candidates(
    response: object, *, slots: int, count: int
) -> tuple[Candidate, ...]:
    """Validate a complete result before assigning any candidate to a write."""
    envelope = record(response)
    if set(envelope) != {"decisions"}:
        raise ValueError("Unexpected shared-source response fields")
    decisions: dict[int, Candidate] = {}
    for value in items(envelope["decisions"]):
        row = dict(record(value))
        index = integer(row.pop("index", None))
        basis = text(row.pop("basis", None))
        if not 0 <= index < count or index in decisions:
            raise ValueError("Unknown or repeated claim index")
        if not basis.strip() or len(basis.encode("utf-8")) > 2048:
            raise ValueError("Shared decision requires a bounded basis")
        verdict, witnesses = check_witnesses(row, slots)
        decisions[index] = Candidate(verdict, witnesses, basis)
    if len(decisions) != count:
        raise ValueError("Shared response omitted a claim")
    return tuple(decisions[index] for index in range(count))
