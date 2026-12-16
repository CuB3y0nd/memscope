"""Exercise shared-source planning and response assignment without egress."""

import json
from pathlib import Path

import pytest

from benchmarks.evaluators.integrity_inputs import plan_turns
from benchmarks.evaluators.semantic.codex import CodexSubscriptionReview
from benchmarks.evaluators.semantic.shared_entailment import candidates
from benchmarks.evaluators.source_integrity import review


def _check(
    event: str,
    text: str,
    *,
    extraction: str = "extract",
    source: str = "source",
    premises: tuple[str, ...] = (
        "user: considering a trip",
        "assistant: suggestion",
    ),
) -> dict[str, object]:
    subject = {"source_id": source, "event_id": event}
    return {
        "status": "pending",
        "subject": subject,
        "extraction_event_id": extraction,
        "check": {
            "job_id": f"job-{event}",
            "through": "10",
            "request_sha256": f"digest-{event}",
            "rule": {"id": "fidelity", "revision": "2"},
            "subject": subject,
            "requests": [
                {"kind": "entails", "claim": text, "premises": premises}
            ],
            "data": None,
        },
    }


def _write(folder: Path, *checks: dict[str, object]) -> Path:
    artifact = folder / "pending.jsonl"
    artifact.write_text("".join(json.dumps(row) + "\n" for row in checks))
    return artifact


def test_shares_only_the_same_extraction_and_ordered_input(
    tmp_path: Path,
) -> None:
    """Equal text across events or across grants never establishes shared input."""
    repeated = (
        "assistant: suggestion",
        "user: considering a trip",
        "assistant: suggestion",
    )
    checks = _write(
        tmp_path,
        _check("1", "considering", premises=repeated),
        _check("2", "planning", premises=repeated),
        _check("3", "separate", extraction="elsewhere", premises=repeated),
        _check("4", "other source", source="other", premises=repeated),
        _check("5", "different order", premises=tuple(sorted(repeated))),
    )
    first, *separate = plan_turns(checks, max_checks=5, shared=True)
    assert first.premises == repeated
    assert first.claims == ("considering", "planning")
    assert [entry.job_id for entry in first.checks] == ["job-1", "job-2"]
    assert [turn.claims for turn in separate] == [
        ("separate",),
        ("other source",),
        ("different order",),
    ]
    assert first.payload() == json.dumps(
        {
            "premises": repeated,
            "claims": [
                {"index": 0, "claim": "considering"},
                {"index": 1, "claim": "planning"},
            ],
        },
        separators=(",", ":"),
    )
    assert len(plan_turns(checks, max_checks=5, shared=False)) == 5


def test_grouping_keeps_the_limit_on_individual_checks(tmp_path: Path) -> None:
    """Require approval for all selected writes before dispatch."""
    checks = _write(tmp_path, _check("1", "one"), _check("2", "two"))
    with pytest.raises(ValueError, match="approved check count"):
        plan_turns(checks, max_checks=1, shared=True)


def test_rejects_a_repeated_check_before_dispatch(tmp_path: Path) -> None:
    """Prevent repeated jobs or subjects from inflating decision counts."""
    checks = _write(tmp_path, _check("1", "one"), _check("1", "one"))
    with pytest.raises(ValueError, match="Duplicate"):
        plan_turns(checks, max_checks=2, shared=True)


def test_splits_before_the_shared_claim_limit(tmp_path: Path) -> None:
    """Keep the number of independent claims in one model turn bounded."""
    checks = _write(tmp_path, *[_check(str(i), str(i)) for i in range(7)])
    assert [
        len(turn.checks)
        for turn in plan_turns(checks, max_checks=7, shared=True)
    ] == [6, 1]


def test_decisions_are_assigned_by_index_and_keep_exact_witnesses() -> None:
    """Resolve ordered witnesses after validating the complete result."""
    supported = {
        "index": 0,
        "verdict": "supported",
        "witnesses": [2],
        "basis": "Source",
    }
    unsupported = {
        "index": 1,
        "verdict": "unsupported",
        "witnesses": [],
        "basis": "No commitment",
    }
    a, b = candidates({"decisions": [unsupported, supported]}, slots=3, count=2)
    assert (a.verdict, a.witnesses, b.verdict, b.basis) == (
        "supported",
        [2],
        "unsupported",
        "No commitment",
    )
    for rows in (
        [supported],
        [supported, supported],
        [{**unsupported, "index": 3}],
    ):
        with pytest.raises(ValueError):
            candidates({"decisions": rows}, slots=3, count=2)


def test_shared_review_retains_check_identity_and_meters_one_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run the internal transport seam with reversed provider response order."""
    checks = _write(
        tmp_path, _check("1", "considering"), _check("2", "planning")
    )
    sent: list[object] = []

    def transport(
        _runner: CodexSubscriptionReview,
        evidence: str,
        _instructions: str,
        _schema: object,
    ) -> tuple[dict[str, object], dict[str, object]]:
        sent.append(json.loads(evidence))
        return {
            "decisions": [
                {
                    "index": 1,
                    "verdict": "unsupported",
                    "witnesses": [],
                    "basis": "No commitment",
                },
                {
                    "index": 0,
                    "verdict": "supported",
                    "witnesses": [0],
                    "basis": "User statement",
                },
            ]
        }, {"input_tokens": 42}

    monkeypatch.setattr(CodexSubscriptionReview, "_turn", transport)
    output = tmp_path / "candidates.jsonl"
    review(checks, output, max_requests=2, shared=True)
    first, second = map(json.loads, output.read_text().splitlines())
    assert [
        (r["job_id"], r["request_sha256"], r["candidate"])
        for r in (first, second)
    ] == [
        ("job-1", "digest-1", "supported"),
        ("job-2", "digest-2", "unsupported"),
    ]
    assert len(sent) == 1
    assert first["turn"]["input_tokens"] == 42 and "turn" not in second
    assert first["turn_index"] == second["turn_index"]


def test_invalid_group_records_every_affected_check_as_unresolved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Preserve each failed check without attributing a partial model response."""
    checks = _write(
        tmp_path, _check("1", "considering"), _check("2", "planning")
    )

    def incomplete(
        _runner: CodexSubscriptionReview,
        _evidence: str,
        _instructions: str,
        _schema: object,
    ) -> tuple[dict[str, object], dict[str, object]]:
        return {"decisions": []}, {}

    monkeypatch.setattr(CodexSubscriptionReview, "_turn", incomplete)
    output = tmp_path / "candidates.jsonl"
    with pytest.raises(ValueError, match="omitted"):
        review(checks, output, max_requests=2, shared=True)
    assert [
        (row["job_id"], row["status"])
        for row in map(json.loads, output.read_text().splitlines())
    ] == [("job-1", "unresolved"), ("job-2", "unresolved")]
