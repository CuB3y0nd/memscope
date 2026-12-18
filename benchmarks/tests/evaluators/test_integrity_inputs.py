"""Exercise shared-source planning and response assignment without egress."""

import json
from pathlib import Path

import pytest

from benchmarks.evaluators.integrity_inputs import plan_turns
from benchmarks.evaluators.semantic.codex import CodexSubscriptionReview
from benchmarks.evaluators.semantic.shared_entailment import candidates
from benchmarks.evaluators.source_integrity import review
from benchmarks.inputs.json_fields import record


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
            "check": {"id": "fidelity", "revision": "2"},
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


@pytest.fixture
def live_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path]:
    """Supply linked exports and the separately retained Core responses."""
    scope = {
        "operation_id": "add",
        "session_id": "s",
        "producer_id": "p",
        "producer_epoch": "1",
    }

    def event(
        identity: str, sequence: int, payload: dict[str, object]
    ) -> dict[str, object]:
        return {
            "source_id": "source",
            "position": str(sequence),
            "observation": {
                **scope,
                "event_id": identity,
                "sequence": str(sequence),
                "payload": payload,
            },
        }

    events = [
        event(
            "extract",
            1,
            {
                "kind": "operation",
                "name": "extract",
                "status": "returned",
                "inputs": {
                    "request": {"status": "available", "text": "recorded"}
                },
            },
        )
    ]
    rows = []
    pending = {}
    for index, claim in enumerate(("considering", "planning"), 1):
        row = {**_check(str(index), claim), "position": str(index + 1)}
        rows.append(row)
        check = record(row["check"])
        pending[check["job_id"]] = json.loads(json.dumps(check))
        events.append(
            event(
                str(index),
                index + 1,
                {
                    "kind": "mutation",
                    "change": "write",
                    "text": claim,
                    "extraction_event_id": "extract",
                },
            )
        )
    journal = tmp_path / "journal.json"
    journal.write_text(json.dumps({"through": "10", "events": events}))

    def read(_binary: Path, *arguments: str) -> object:
        assert arguments[:2] == ("pending", "--job-id")
        return pending[arguments[2]]

    monkeypatch.setattr(
        "benchmarks.evaluators.source_integrity.check_command", read
    )
    return _write(tmp_path, *rows), journal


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


def test_combined_byte_limit_keeps_each_complete_predicate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Split two individually admissible claims when their UTF-8 group is too large."""
    monkeypatch.setattr(
        "benchmarks.evaluators.integrity_inputs.MAX_INPUT_BYTES", 280
    )
    premises = ("é" * 60,)
    checks = _write(
        tmp_path,
        _check("1", "a" * 80, premises=premises),
        _check("2", "b" * 80, premises=premises),
    )
    first, second = plan_turns(checks, max_checks=2, shared=True)
    assert first.premises == second.premises == premises


def test_keeps_different_knowledge_boundaries_in_separate_turns(
    tmp_path: Path,
) -> None:
    """A later write cannot contribute a claim to an earlier check boundary."""
    earlier, later = _check("one", "considering"), _check("two", "planning")
    record(later["check"])["through"] = "12"
    checks = _write(tmp_path, earlier, later)
    assert len(plan_turns(checks, max_checks=2, shared=True)) == 2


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
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    live_checks: tuple[Path, Path],
) -> None:
    """Run the internal transport seam with reversed provider response order."""
    checks, journal = live_checks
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
    review(
        checks,
        output,
        max_requests=2,
        shared=True,
        journal=journal,
        binary=Path("memscope"),
    )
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
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    live_checks: tuple[Path, Path],
) -> None:
    """Preserve each failed check without attributing a partial model response."""
    checks, journal = live_checks

    def incomplete(
        _runner: CodexSubscriptionReview,
        _evidence: str,
        _instructions: str,
        _schema: object,
    ) -> tuple[dict[str, object], dict[str, object]]:
        return {"decisions": []}, {"input_tokens": 42}

    monkeypatch.setattr(CodexSubscriptionReview, "_turn", incomplete)
    output = tmp_path / "candidates.jsonl"
    with pytest.raises(ValueError, match="omitted"):
        review(
            checks,
            output,
            max_requests=2,
            shared=True,
            journal=journal,
            binary=Path("memscope"),
        )
    first, second = map(json.loads, output.read_text().splitlines())
    assert first["turn"]["input_tokens"] == 42 and "turn" not in second
    assert [
        (row["job_id"], row["status"])
        for row in map(json.loads, output.read_text().splitlines())
    ] == [("job-1", "unresolved"), ("job-2", "unresolved")]


def test_edited_premises_never_reach_the_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    live_checks: tuple[Path, Path],
) -> None:
    """Re-resolve the approved input before sharing bytes from an export."""
    checks, journal = live_checks
    checks.write_text(
        checks.read_text().replace("considering a trip", "already planning")
    )

    def unexpected(*_args: object) -> None:
        pytest.fail("The edited evidence reached the provider")

    monkeypatch.setattr(CodexSubscriptionReview, "_turn", unexpected)
    with pytest.raises(
        ValueError, match="differ from the authorized pending check"
    ):
        review(
            checks,
            tmp_path / "failed.jsonl",
            max_requests=2,
            shared=True,
            journal=journal,
            binary=Path("memscope"),
        )
