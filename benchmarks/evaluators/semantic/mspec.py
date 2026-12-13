"""Run the MemSpec fixture evaluator before dispatching an independent review."""

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from benchmarks.evaluators.semantic.review import (
    SlotRef,
    check_witnesses,
)
from benchmarks.inputs.json_fields import items, record, text


@dataclass(frozen=True)
class RetrievalSubject:
    """Actual archived event and the completeness of its native response."""

    source_id: str
    observation: dict[str, object]
    complete: bool


@dataclass(frozen=True)
class Satisfaction:
    """One complete private request selected by compiled MSL."""

    criterion_name: str
    criterion: str
    actual: tuple[str, ...]
    evidence: tuple[str, ...]
    digest: str


@dataclass(frozen=True)
class PreparedCheck:
    """The offline rule's result and its optional unresolved request."""

    result: dict[str, object]
    request: Satisfaction | None


def prepare_check(
    binary: Path,
    spec: Path,
    rule: str,
    subject: RetrievalSubject | None,
    claim: str,
    slot_text: tuple[str, ...],
) -> PreparedCheck:
    """Send original admitted evidence and one independent input to MemSpec.

    Retain the language outcome and exact source identity. Keep request bodies
    in the private worker process. The model cannot choose the rule, subject,
    criterion, or texts to use.
    """
    fixture = {
        "rule": rule,
        "subject": (
            {
                "source_id": subject.source_id,
                "observation": subject.observation,
                "complete": subject.complete,
            }
            if subject is not None
            else None
        ),
        "input": {"parameter": "required", "complete": True, "texts": [claim]},
    }
    completed = subprocess.run(
        [str(binary.resolve()), "spec", "test", str(spec), "--fixtures", "-"],
        input=json.dumps(fixture),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
        env={},
    )
    if completed.returncode != 0:
        raise ValueError(
            f"MemSpec fixture evaluation failed: {completed.stderr.strip()}"
        )
    result = record(json.loads(completed.stdout))
    expected_subject = (
        {
            "source_id": subject.source_id,
            "event_id": subject.observation["event_id"],
        }
        if subject is not None
        else None
    )
    if result["rule"] != rule or result["subject"] != expected_subject:
        raise ValueError("The rule result does not match the selected subject")
    requests = items(result.pop("semantic_requests"))
    if not requests:
        return PreparedCheck(result, None)
    if (
        len(requests) != 1
        or result["outcome"] != "inconclusive"
        or subject is None
        or not subject.complete
    ):
        raise ValueError("Expected one complete recall obligation")
    query = record(requests[0])
    actual = tuple(map(text, items(query["actual"])))
    evidence = tuple(map(text, items(query["evidence"])))
    if actual != slot_text or evidence != (claim,):
        raise ValueError(
            "The requested text differs from the admitted evidence"
        )
    digest = hashlib.sha256(
        json.dumps(
            {
                "rule": result["source_digest"],
                "subject": expected_subject,
                **query,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return PreparedCheck(
        result,
        Satisfaction(
            text(query["criterion_name"]),
            text(query["criterion"]),
            actual,
            evidence,
            digest,
        ),
    )


def candidate_result(
    request: Satisfaction, response: object, references: tuple[SlotRef, ...]
) -> dict[str, object]:
    """Preserve the model candidate and its exact witness slots separately."""
    verdict, witnesses = check_witnesses(response, len(references))
    return {
        "method_verdict": verdict,
        "criterion": request.criterion_name,
        "request_sha256": request.digest,
        "evidence": references,
        "witnesses": [references[index] for index in witnesses],
    }
