"""Finalize an independently reviewed predicate in its original Journal."""

import json
from pathlib import Path
from typing import BinaryIO

from memscope_runner.fields import items, record, text
from memscope_runner.worker import settle

_MAX_REVIEW_BYTES = 64 * 1024


def _review_object(fields: list[tuple[str, object]]) -> dict[str, object]:
    """Preserve unambiguous reviewer intent before forwarding JSON to Core."""
    value = dict(fields)
    if len(value) != len(fields):
        raise ValueError("The independent review contains duplicate fields")
    return value


def persist_review(
    binary: Path,
    registration: dict[str, object],
    pending: dict[str, object],
    output: Path,
    reviewer: BinaryIO,
    *,
    database: str | None = None,
) -> None:
    """Store one independent review and read it back before Journal teardown.

    The reviewer supplies the exact pending request digest and explicit
    decisions. Core rechecks the frozen evidence and current authorization.
    Both the submitted decision and the stored result stay in private evidence.
    """
    if registration["status"] != "pending":
        raise ValueError("The replay has no pending semantic check to review")
    job = text(registration["job_id"])
    if pending["job_id"] != job:
        raise ValueError("The pending check does not match the registered job")
    if output.exists():
        raise ValueError("The review output already exists")
    raw = reviewer.readline(_MAX_REVIEW_BYTES + 1)
    if not raw or len(raw) > _MAX_REVIEW_BYTES:
        raise ValueError("Provide one bounded JSON line of verified decisions")
    verification = record(json.loads(raw, object_pairs_hook=_review_object))
    if verification.get("request_sha256") != pending["request_sha256"]:
        raise ValueError(
            "The independent review request does not match the pending check"
        )
    decisions = items(verification["decisions"])
    required = {"holds", "witnesses", "basis"}
    if any(
        not required <= set(record(decision)) <= required | {"state_failure"}
        for decision in decisions
    ):
        raise ValueError(
            "Each review decision requires explicit holds, witnesses, and basis"
        )
    settle(binary, job, verification, output, database=database)
