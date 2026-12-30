"""Freeze and evaluate each concern covered by one exact patch."""

import json

from memscope_runner.fields import integer, items, record, text
from memscope_runner.workflow import Row

ANSWER_PREFIX = "MemScope repair answer\n"


def covered(proposal: Row) -> list[int]:
    """Return the ordered stable concern numbers carried by the edits."""
    return sorted(
        {
            integer(key)
            for edit in map(record, items(proposal.get("edits", [])))
            for key in items(edit["concerns"])
        }
    )


def freeze(
    review: Row,
    decision: Row,
    keys: list[int],
    source: str,
    memory: str,
    *,
    anchors: dict[int, str] | None = None,
) -> bool:
    """Freeze overall correctness and exact fault criteria before observing answers."""
    criteria = (
        list(map(record, items(review.get("concern_expectations", []))))
        if keys
        else [
            {
                **record(review["affected_evidence"]),
                "concern": 0,
                "answer": review["affected_expectation"],
            }
        ]
    )
    if sorted(integer(entry["concern"]) for entry in criteria) != (keys or [0]):
        return False
    fields: tuple[str, ...] = (
        "source_quote",
        "memory_quote",
        "answer",
        "fault",
    )
    for field in fields:
        values = {
            " ".join(text(entry[field]).casefold().split())
            for entry in criteria
        }
        if len(values) != len(criteria):
            return False
    for entry in criteria:
        quote = text(entry["source_quote"])
        anchor = anchors.get(integer(entry["concern"]), "") if anchors else ""
        if (
            any(
                not text(entry[field]).strip()
                or len(text(entry[field]).encode()) > 512
                for field in fields
            )
            or quote not in source
            or text(entry["memory_quote"]) not in memory
            or (
                anchors is not None
                and (not anchor or quote not in anchor and anchor not in quote)
            )
        ):
            return False
    ordered = sorted(criteria, key=lambda entry: integer(entry["concern"]))
    decision["affected_expectation"] = ANSWER_PREFIX + json.dumps(
        {
            "overall": review["affected_expectation"],
            "source": source,
            "parts": [
                {
                    "concern": entry["concern"],
                    "quote": entry["source_quote"],
                    "memory_quote": entry["memory_quote"],
                    "requirement": entry["answer"],
                    "fault": entry["fault"],
                }
                for entry in ordered
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return True
