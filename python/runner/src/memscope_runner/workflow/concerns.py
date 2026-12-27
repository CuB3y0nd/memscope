"""Freeze and evaluate each concern covered by one exact patch."""

import json

from memscope_runner.fields import integer, items, record, text
from memscope_runner.workflow import Row

PREFIX = "MemScope repair criteria\n"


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
    *,
    anchors: dict[int, str] | None = None,
) -> bool:
    """Require independent, source-backed state and answer criteria for each edit."""
    criteria = list(map(record, items(review.get("concern_expectations", []))))
    if sorted(integer(entry["concern"]) for entry in criteria) != keys:
        return False
    for field in ("source_quote", "state", "answer"):
        values = {
            " ".join(text(entry[field]).casefold().split())
            for entry in criteria
        }
        if len(values) != len(keys):
            return False
    for entry in criteria:
        quote = text(entry["source_quote"])
        anchor = anchors.get(integer(entry["concern"]), "") if anchors else ""
        if (
            any(
                not text(entry[field]).strip()
                or len(text(entry[field]).encode()) > 512
                for field in ("source_quote", "state", "answer")
            )
            or quote not in source
            or (
                anchors is not None
                and (not anchor or quote not in anchor and anchor not in quote)
            )
        ):
            return False
    for field, kind in (
        ("state_reference", "state"),
        ("affected_expectation", "answer"),
    ):
        decision[field] = PREFIX + json.dumps(
            {
                "overall": review[field],
                "source": source,
                "parts": [
                    {
                        "concern": entry["concern"],
                        "quote": entry["source_quote"],
                        "requirement": entry[kind],
                    }
                    for entry in sorted(
                        criteria, key=lambda entry: integer(entry["concern"])
                    )
                ],
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
    return True


def predicates(request: Row) -> list[Row]:
    """Evaluate each frozen obligation against the same actual observation."""
    evidence = request["evidence"]
    if (
        not isinstance(evidence, list)
        or not evidence
        or not isinstance(evidence[-1], str)
        or not evidence[-1].startswith(PREFIX)
    ):
        return [request]
    criteria = record(json.loads(evidence[-1][len(PREFIX) :]))
    requirements = [text(criteria["overall"])]
    for part in map(record, items(criteria["parts"])):
        requirements.append(
            f"{text(part['requirement'])}\nSource passage: {text(part['quote'])}"
        )
    return [
        {
            **request,
            "evidence": [
                *evidence[:-1],
                f"Required: {requirement}\n\nVerified source:\n{criteria['source']}",
            ],
        }
        for requirement in requirements
    ]
